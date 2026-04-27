(function () {
  var _scriptSrc = (document.currentScript && document.currentScript.src) || "";

  var REDIRECT_FLAG = "cl-auth-redirecting";
  var SETTLE_MS = 1500;
  var CHECK_INTERVAL_MS = 1000;

  // ---------------------------------------------------------------------------
  // Session timeout — values fetched from GET /auth/config at startup.
  // Fallbacks are used only if the fetch fails.
  // ---------------------------------------------------------------------------
  var _IDLE_TIMEOUT_MS = 40000;   // fallback: 40 s
  var _WARN_BEFORE_MS  = 30000;   // fallback: 30 s
  var _WARN_DELAY_MS   = _IDLE_TIMEOUT_MS - _WARN_BEFORE_MS;

  function _fetchConfig(callback) {
    var xhr = new XMLHttpRequest();
    xhr.open("GET", _apiBase() + "/auth/config", true);
    xhr.timeout = 3000;
    xhr.onload = function () {
      if (xhr.status === 200) {
        try { callback(JSON.parse(xhr.responseText)); return; } catch (_) {}
      }
      callback(null);
    };
    xhr.onerror = xhr.ontimeout = function () { callback(null); };
    xhr.send();
  }

  var _warnTimer = null;
  var _warnModal = null;
  var _countdownInterval = null;
  var _idleDeadline = 0;
  var _badge = null;
  var _badgeInterval = null;

  var _redirectTimer = null;
  var _observer = null;
  var _bodyHidden = false;

  // ---------------------------------------------------------------------------
  // Login / logout URLs
  // ---------------------------------------------------------------------------
  function _apiBase() {
    if (_scriptSrc) {
      try {
        var params = new URL(_scriptSrc).searchParams;
        var base = params.get("login_base");
        if (base) return base.replace(/\/$/, "");
      } catch (_) {}
    }
    try {
      var url = new URL(window.location.href);
      url.port = "8000";
      url.pathname = "/";
      url.search = "";
      return url.toString().replace(/\/$/, "");
    } catch (_) {}
    return "http://localhost:8000";
  }

  function loginUrl() {
    return _apiBase() + "/login";
  }

  function logoutUrl() {
    return _apiBase() + "/auth/logout";
  }

  // ---------------------------------------------------------------------------
  // State checks
  // ---------------------------------------------------------------------------
  function hasAuthCookie() {
    // auth_token is httpOnly so JavaScript cannot read it. auth_presence is a
    // non-httpOnly companion set alongside auth_token at login and cleared at
    // logout — it carries no sensitive data, only acts as a JS-visible flag.
    return document.cookie
      .split(";")
      .map(function (item) { return item.trim(); })
      .some(function (item) { return item.startsWith("auth_presence="); });
  }

  function onChainlitLoginPage() {
    return window.location.pathname === "/login";
  }

  function unauthenticatedMessagePresent() {
    var bodyText = (document.body && document.body.innerText || "").toLowerCase();
    return (
      bodyText.includes("401") ||
      bodyText.includes("unauthorized") ||
      bodyText.includes("unauthenticated") ||
      bodyText.includes("unable to sign in")
    );
  }

  // ---------------------------------------------------------------------------
  // Body visibility — hide immediately when on /login so there is no flash,
  // restore it if auth resolves successfully.
  // ---------------------------------------------------------------------------
  function hideBody() {
    if (!_bodyHidden && document.body) {
      document.body.style.visibility = "hidden";
      _bodyHidden = true;
    }
  }

  function showBody() {
    if (_bodyHidden && document.body) {
      document.body.style.visibility = "";
      _bodyHidden = false;
    }
  }

  // ---------------------------------------------------------------------------
  // Redirect
  // ---------------------------------------------------------------------------
  function redirectToLogin(force) {
    if (!force && window.sessionStorage.getItem(REDIRECT_FLAG) === "1") {
      return;
    }
    window.sessionStorage.setItem(REDIRECT_FLAG, "1");
    window.location.replace(loginUrl());
  }

  function clearRedirectFlag() {
    if (hasAuthCookie()) {
      window.sessionStorage.removeItem(REDIRECT_FLAG);
    }
  }

  // ---------------------------------------------------------------------------
  // Settle timer — fallback if MutationObserver never fires
  // ---------------------------------------------------------------------------
  function cancelRedirect() {
    if (_redirectTimer) {
      clearTimeout(_redirectTimer);
      _redirectTimer = null;
    }
  }

  function scheduleRedirect() {
    if (_redirectTimer) {
      return;
    }
    _redirectTimer = setTimeout(function () {
      _redirectTimer = null;
      if (!hasAuthCookie() && (onChainlitLoginPage() || unauthenticatedMessagePresent())) {
        redirectToLogin(true);
      }
    }, SETTLE_MS);
  }

  // ---------------------------------------------------------------------------
  // MutationObserver — redirect the instant React renders the error text
  // ---------------------------------------------------------------------------
  function stopObserving() {
    if (_observer) {
      _observer.disconnect();
      _observer = null;
    }
  }

  function startObserving() {
    if (_observer || !window.MutationObserver) {
      return;
    }
    _observer = new MutationObserver(function () {
      if (!hasAuthCookie() && unauthenticatedMessagePresent()) {
        stopObserving();
        cancelRedirect();
        redirectToLogin(true);
      }
    });
    _observer.observe(document.body, { childList: true, subtree: true });
  }

  // ---------------------------------------------------------------------------
  // Core check — called on every navigation event and interval tick
  // ---------------------------------------------------------------------------
  function checkAuthState() {
    clearRedirectFlag();
    if (hasAuthCookie()) {
      cancelRedirect();
      stopObserving();
      showBody();
      // Ensure idle timer is running while authenticated.
      if (!_warnTimer && !_warnModal) { _resetIdleTimer(); }
      return;
    }
    // Not authenticated — stop idle timer, dismiss modal, hide badge.
    if (_warnTimer) { clearTimeout(_warnTimer); _warnTimer = null; }
    _idleDeadline = 0;
    _dismissWarnModal();
    if (_badge) { _badge.style.display = "none"; }
    // auth_presence cookie is gone — user has logged out (or was never logged in).
    if (unauthenticatedMessagePresent()) {
      stopObserving();
      cancelRedirect();
      redirectToLogin(true);
      return;
    }
    if (onChainlitLoginPage()) {
      // Hide immediately — prevents any flash while we wait for the auth check
      // or MutationObserver to confirm the user is genuinely unauthenticated.
      hideBody();
      startObserving();
      scheduleRedirect();
      return;
    }
    // On the Chainlit app without auth_presence — covers bfcache restores after
    // logout where React UI is still in memory but cookies are already cleared.
    redirectToLogin(true);
  }

  // ---------------------------------------------------------------------------
  // Logout button intercept
  // Chainlit renders a "Logout" menu item (text = "Logout") inside the user
  // profile dropdown. Because the auth_token cookie is httpOnly, JS cannot
  // clear it directly. We intercept the click, call POST /auth/logout on the
  // API server (which expires the cookie), then hard-navigate to the login page.
  // ---------------------------------------------------------------------------
  function _handleLogoutClick(e) {
    e.preventDefault();
    e.stopImmediatePropagation();
    // Navigate directly — full-page GET bypasses CORS so the browser sends the
    // httpOnly cookie; the server expires it and redirects to /login.
    window.location.replace(logoutUrl());
  }

  function _attachLogoutInterceptor(el) {
    if (el._clLogoutHooked) return;
    el._clLogoutHooked = true;
    el.addEventListener("click", _handleLogoutClick, true);
  }

  function _scanForLogoutButton() {
    var candidates = document.querySelectorAll(
      "li[role='menuitem'], button, a, [role='menuitem']"
    );
    for (var i = 0; i < candidates.length; i++) {
      var el = candidates[i];
      if ((el.textContent || "").trim() === "Logout") {
        _attachLogoutInterceptor(el);
      }
    }
  }

  // ---------------------------------------------------------------------------
  // Session timeout modal
  // ---------------------------------------------------------------------------
  function _dismissWarnModal() {
    if (_countdownInterval) { clearInterval(_countdownInterval); _countdownInterval = null; }
    if (_warnModal && _warnModal.parentNode) { _warnModal.parentNode.removeChild(_warnModal); }
    _warnModal = null;
  }

  function _showWarnModal() {
    if (_warnModal || !hasAuthCookie()) return;
    var deadline = Date.now() + _WARN_BEFORE_MS;

    var overlay = document.createElement("div");
    overlay.style.cssText = "position:fixed;top:0;left:0;width:100%;height:100%;z-index:99999;pointer-events:none;display:flex;align-items:center;justify-content:center;";

    var box = document.createElement("div");
    box.style.cssText = "background:rgba(0,0,0,0.75);border-radius:8px;padding:18px 28px;text-align:center;font-family:sans-serif;";

    var msg = document.createElement("p");
    msg.style.cssText = "margin:0;color:#fff;font-size:14px;line-height:1.5;";

    function _updateMsg(secs) {
      msg.textContent = "Session expiring in " + secs + "s — move the mouse to stay signed in.";
    }
    _updateMsg(Math.ceil(_WARN_BEFORE_MS / 1000));

    box.appendChild(msg);
    overlay.appendChild(box);
    document.body.appendChild(overlay);
    _warnModal = overlay;

    _countdownInterval = setInterval(function() {
      var left = Math.ceil((deadline - Date.now()) / 1000);
      if (left <= 0) {
        clearInterval(_countdownInterval);
        _countdownInterval = null;
        _dismissWarnModal();
        window.location.replace(logoutUrl());
        return;
      }
      _updateMsg(left);
    }, 500);
  }

  // ---------------------------------------------------------------------------
  // Session countdown badge
  // ---------------------------------------------------------------------------
  function _formatMs(ms) {
    var secs = Math.max(0, Math.ceil(ms / 1000));
    var m = Math.floor(secs / 60);
    var s = secs % 60;
    return m + ":" + (s < 10 ? "0" : "") + s;
  }

  function _createBadge() {
    var el = document.createElement("div");
    el.style.cssText = [
      "position:fixed",
      "bottom:12px",
      "right:12px",
      "z-index:99998",
      "padding:4px 9px",
      "border-radius:12px",
      "font-family:monospace",
      "font-size:11px",
      "pointer-events:none",
      "transition:background 0.4s,color 0.4s,opacity 0.4s",
      "background:rgba(0,0,0,0.08)",
      "color:#888",
      "opacity:0.7",
    ].join(";");
    document.body.appendChild(el);
    return el;
  }

  function _updateBadge() {
    if (!_badge) return;
    if (!hasAuthCookie() || _idleDeadline === 0) {
      _badge.style.display = "none";
      return;
    }
    var remaining = _idleDeadline - Date.now();
    _badge.style.display = "";
    _badge.textContent = "Session: " + _formatMs(remaining);
    if (remaining <= _WARN_BEFORE_MS) {
      _badge.style.background = "rgba(220,38,38,0.12)";
      _badge.style.color = "#dc2626";
      _badge.style.opacity = "1";
      _badge.style.fontWeight = "700";
    } else if (remaining <= _WARN_BEFORE_MS * 2) {
      _badge.style.background = "rgba(234,88,12,0.10)";
      _badge.style.color = "#ea580c";
      _badge.style.opacity = "0.9";
      _badge.style.fontWeight = "600";
    } else {
      _badge.style.background = "rgba(0,0,0,0.08)";
      _badge.style.color = "#888";
      _badge.style.opacity = "0.7";
      _badge.style.fontWeight = "400";
    }
  }

  function _resetIdleTimer() {
    _dismissWarnModal();
    if (_warnTimer) { clearTimeout(_warnTimer); _warnTimer = null; }
    if (!hasAuthCookie()) return;
    _idleDeadline = Date.now() + _IDLE_TIMEOUT_MS;
    _warnTimer = setTimeout(_showWarnModal, _WARN_DELAY_MS);
  }

  function _startIdleTracking() {
    ["mousemove", "click", "keydown", "scroll", "touchstart"].forEach(function(evt) {
      document.addEventListener(evt, _resetIdleTimer, { passive: true });
    });
    _badge = _createBadge();
    _badgeInterval = setInterval(_updateBadge, 1000);
    _resetIdleTimer();
  }

  var _logoutObserver = null;

  function _startLogoutObserver() {
    if (_logoutObserver || !window.MutationObserver) return;
    _logoutObserver = new MutationObserver(function () {
      _scanForLogoutButton();
    });
    _logoutObserver.observe(document.documentElement, {
      childList: true,
      subtree: true,
    });
  }

  // ---------------------------------------------------------------------------
  // SPA navigation intercept
  // ---------------------------------------------------------------------------
  var _pushState = history.pushState.bind(history);
  history.pushState = function () {
    _pushState.apply(history, arguments);
    checkAuthState();
  };
  var _replaceState = history.replaceState.bind(history);
  history.replaceState = function () {
    _replaceState.apply(history, arguments);
    checkAuthState();
  };
  window.addEventListener("popstate", checkAuthState);

  // When the browser restores this page from the Back-Forward Cache (bfcache),
  // Chainlit's React state is still fully authenticated in memory. Force a hard
  // reload so Chainlit re-runs header_auth_callback — if the cookie was cleared
  // by logout, auth fails and auth_redirect sends the user back to login.
  window.addEventListener("pageshow", function (e) {
    if (e.persisted) {
      window.location.reload();
    }
  });

  window.addEventListener("load", checkAuthState);
  window.setInterval(checkAuthState, CHECK_INTERVAL_MS);

  _startLogoutObserver();
  _fetchConfig(function (cfg) {
    if (cfg) {
      _IDLE_TIMEOUT_MS = (cfg.idle_timeout_seconds || 40) * 1000;
      _WARN_BEFORE_MS  = (cfg.warn_before_seconds  || 30) * 1000;
      _WARN_DELAY_MS   = _IDLE_TIMEOUT_MS - _WARN_BEFORE_MS;
    }
    _startIdleTracking();
  });
})();
