(function () {
  var INSERT_MARKER = "data-cl-clear-history-menu-item";
  var DIALOG_MARKER = "data-cl-clear-history-dialog";
  var MENU_LABEL = "대화 초기화";
  var MENU_DESCRIPTION =
    "현재 계정의 모든 대화 기록을 삭제합니다. 이 작업은 되돌릴 수 없습니다.";
  var CANCEL_LABEL = "취소";
  var CONFIRM_LABEL = "삭제";
  var state = {
    modal: null,
    trigger: null,
    escHandler: null,
    isDeleting: false,
  };

  function normalize(text) {
    return String(text || "")
      .toLowerCase()
      .replace(/\s+/g, " ")
      .trim();
  }

  function isLogoutLabel(text) {
    var t = normalize(text);
    return t === "logout" || t === "log out" || t === "로그아웃";
  }

  function findLogoutMenuItems() {
    return Array.prototype.filter.call(
      document.querySelectorAll('[role="menuitem"], button, a, div'),
      function (el) {
        if (!el || el.hasAttribute(INSERT_MARKER)) {
          return false;
        }
        return isLogoutLabel(el.textContent);
      }
    );
  }

  function setInlineStyles(el, styles) {
    Object.keys(styles).forEach(function (key) {
      el.style[key] = styles[key];
    });
  }

  function disableButton(button, disabled, loadingLabel) {
    if (!button) {
      return;
    }
    button.disabled = disabled;
    if (disabled) {
      button.dataset.originalLabel = button.textContent || "";
      button.textContent = loadingLabel;
      button.style.opacity = "0.72";
      button.style.cursor = "not-allowed";
    } else {
      button.textContent = button.dataset.originalLabel || button.textContent || "";
      button.style.opacity = "1";
      button.style.cursor = "pointer";
    }
  }

  function getFetchErrorMessage(response, bodyText) {
    var status = response && response.status ? String(response.status) : "unknown";
    var detail = bodyText ? " (" + bodyText + ")" : "";
    return "요청 실패: status=" + status + detail;
  }

  async function fetchThreadsPage(cursor) {
    var payload = {
      pagination: { first: 50, cursor: cursor || null },
      filter: {},
    };

    var response = await fetch("/project/threads", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify(payload),
    });

    if (!response.ok) {
      var failBody = "";
      try {
        failBody = await response.text();
      } catch (_) {}
      throw new Error(getFetchErrorMessage(response, failBody));
    }

    return response.json();
  }

  async function collectThreadIds() {
    var ids = [];
    var cursor = null;
    var guard = 0;

    while (guard < 200) {
      guard += 1;
      var page = await fetchThreadsPage(cursor);
      var data = (page && page.data) || [];
      var pageInfo = (page && page.pageInfo) || {};

      data.forEach(function (thread) {
        if (thread && typeof thread.id === "string" && thread.id) {
          ids.push(thread.id);
        }
      });

      if (!pageInfo.hasNextPage || !pageInfo.endCursor || data.length === 0) {
        break;
      }
      cursor = pageInfo.endCursor;
    }

    return ids;
  }

  async function deleteSingleThread(threadId) {
    var response = await fetch("/project/thread", {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ threadId: threadId }),
    });

    if (!response.ok) {
      var failBody = "";
      try {
        failBody = await response.text();
      } catch (_) {}
      throw new Error(getFetchErrorMessage(response, failBody));
    }
  }

  async function clearAllThreads() {
    var ids = await collectThreadIds();
    var failures = [];

    for (var i = 0; i < ids.length; i += 1) {
      try {
        await deleteSingleThread(ids[i]);
      } catch (err) {
        failures.push({ threadId: ids[i], error: err });
      }
    }

    return {
      total: ids.length,
      failed: failures.length,
      failures: failures,
    };
  }

  function closeModal() {
    if (state.escHandler) {
      window.removeEventListener("keydown", state.escHandler);
      state.escHandler = null;
    }
    if (state.modal && state.modal.parentNode) {
      state.modal.parentNode.removeChild(state.modal);
    }
    state.modal = null;
    state.isDeleting = false;

    if (state.trigger && typeof state.trigger.focus === "function") {
      state.trigger.focus();
    }
    state.trigger = null;
  }

  function createModal(triggerEl) {
    if (state.modal) {
      return state.modal;
    }

    var overlay = document.createElement("div");
    overlay.setAttribute(DIALOG_MARKER, "1");
    setInlineStyles(overlay, {
      position: "fixed",
      inset: "0",
      zIndex: "2147482000",
      display: "flex",
      alignItems: "center",
      justifyContent: "center",
      padding: "20px",
      background: "hsl(var(--foreground) / 0.38)",
      backdropFilter: "blur(1.5px)",
    });

    var card = document.createElement("div");
    card.setAttribute("role", "dialog");
    card.setAttribute("aria-modal", "true");
    card.setAttribute("aria-labelledby", "clear-history-modal-title");
    card.setAttribute("aria-describedby", "clear-history-modal-desc");
    card.tabIndex = -1;
    setInlineStyles(card, {
      width: "min(460px, 92vw)",
      background: "hsl(var(--card))",
      color: "hsl(var(--card-foreground))",
      border: "1px solid hsl(var(--border))",
      borderRadius: "var(--radius)",
      boxShadow: "0 20px 36px rgba(0, 0, 0, 0.24)",
      padding: "18px",
      lineHeight: "1.45",
    });

    var title = document.createElement("div");
    title.id = "clear-history-modal-title";
    title.textContent = "대화 기록을 초기화할까요?";
    setInlineStyles(title, {
      fontSize: "16px",
      fontWeight: "700",
      marginBottom: "8px",
    });

    var desc = document.createElement("div");
    desc.id = "clear-history-modal-desc";
    desc.textContent = MENU_DESCRIPTION;
    setInlineStyles(desc, {
      fontSize: "14px",
      color: "hsl(var(--muted-foreground))",
      marginBottom: "14px",
    });

    var actionRow = document.createElement("div");
    setInlineStyles(actionRow, {
      display: "flex",
      justifyContent: "flex-end",
      gap: "8px",
    });

    var cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.textContent = CANCEL_LABEL;
    setInlineStyles(cancelBtn, {
      minWidth: "84px",
      borderRadius: "calc(var(--radius) - 2px)",
      border: "1px solid hsl(var(--border))",
      background: "hsl(var(--secondary))",
      color: "hsl(var(--secondary-foreground))",
      padding: "8px 12px",
      fontSize: "14px",
      fontWeight: "600",
      cursor: "pointer",
    });

    var confirmBtn = document.createElement("button");
    confirmBtn.type = "button";
    confirmBtn.textContent = CONFIRM_LABEL;
    setInlineStyles(confirmBtn, {
      minWidth: "84px",
      borderRadius: "calc(var(--radius) - 2px)",
      border: "1px solid hsl(var(--destructive))",
      background: "hsl(var(--destructive))",
      color: "hsl(var(--destructive-foreground))",
      padding: "8px 12px",
      fontSize: "14px",
      fontWeight: "700",
      cursor: "pointer",
    });

    cancelBtn.addEventListener("click", function () {
      if (!state.isDeleting) {
        closeModal();
      }
    });

    confirmBtn.addEventListener("click", async function () {
      if (state.isDeleting) {
        return;
      }

      state.isDeleting = true;
      disableButton(cancelBtn, true, CANCEL_LABEL);
      disableButton(confirmBtn, true, "삭제 중...");

      try {
        var result = await clearAllThreads();
        if (result.total === 0) {
          alert("삭제할 대화 기록이 없습니다.");
          closeModal();
          return;
        }

        if (result.failed === 0) {
          alert("대화 기록이 모두 삭제되었습니다.");
          window.location.reload();
          return;
        }

        console.error("[history-clear] 일부 삭제 실패", result.failures);
        alert(
          "총 " +
            String(result.total) +
            "개 중 " +
            String(result.failed) +
            "개 삭제에 실패했습니다. 잠시 후 다시 시도해 주세요."
        );
      } catch (err) {
        console.error("[history-clear] 삭제 중 오류", err);
        alert("대화 기록 삭제 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.");
      } finally {
        state.isDeleting = false;
        disableButton(cancelBtn, false, CANCEL_LABEL);
        disableButton(confirmBtn, false, CONFIRM_LABEL);
        if (state.modal) {
          confirmBtn.focus();
        }
      }
    });

    overlay.addEventListener("click", function (event) {
      if (event.target === overlay && !state.isDeleting) {
        closeModal();
      }
    });

    state.escHandler = function (event) {
      if (event.key === "Escape" && !state.isDeleting) {
        closeModal();
      }
    };
    window.addEventListener("keydown", state.escHandler);

    actionRow.appendChild(cancelBtn);
    actionRow.appendChild(confirmBtn);
    card.appendChild(title);
    card.appendChild(desc);
    card.appendChild(actionRow);
    overlay.appendChild(card);
    document.body.appendChild(overlay);

    state.modal = overlay;
    state.trigger = triggerEl || null;
    confirmBtn.focus();
    return overlay;
  }

  function buildMenuItem(logoutEl) {
    var tagName = (logoutEl && logoutEl.tagName ? logoutEl.tagName : "button").toLowerCase();
    var el = document.createElement(tagName === "a" ? "button" : tagName);

    el.setAttribute(INSERT_MARKER, "1");
    el.setAttribute("role", "menuitem");
    el.tabIndex = -1;
    el.textContent = MENU_LABEL;

    if (el.tagName === "BUTTON") {
      el.type = "button";
    }

    if (logoutEl && logoutEl.className) {
      el.className = logoutEl.className;
    }

    el.addEventListener("pointermove", function () {
      if (document.activeElement === el) {
        return;
      }
      try {
        el.focus({ preventScroll: true });
      } catch (_) {
        el.focus();
      }
    });

    el.addEventListener("pointerleave", function () {
      if (document.activeElement === el) {
        el.blur();
      }
    });

    el.addEventListener("focus", function () {
      el.setAttribute("data-highlighted", "");
    });

    el.addEventListener("blur", function () {
      el.removeAttribute("data-highlighted");
    });

    el.addEventListener("click", function (e) {
      e.preventDefault();
      e.stopPropagation();
      createModal(el);
    });

    return el;
  }

  function insertMenuItemAboveLogout() {
    var logoutItems = findLogoutMenuItems();
    logoutItems.forEach(function (logoutEl) {
      var parent = logoutEl.parentElement;
      if (!parent) {
        return;
      }

      var alreadyInserted = parent.querySelector("[" + INSERT_MARKER + "]");
      if (alreadyInserted) {
        return;
      }

      parent.insertBefore(buildMenuItem(logoutEl), logoutEl);
    });
  }

  var observer = new MutationObserver(insertMenuItemAboveLogout);

  if (document.body) {
    observer.observe(document.body, { childList: true, subtree: true });
  }

  window.addEventListener("load", insertMenuItemAboveLogout);
  window.setInterval(insertMenuItemAboveLogout, 1000);
})();
