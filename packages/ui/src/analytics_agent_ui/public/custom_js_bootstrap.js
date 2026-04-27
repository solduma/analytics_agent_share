(function () {
  var scriptSrc = (document.currentScript && document.currentScript.src) || "";
  var loaded = Object.create(null);

  function getQueryParam(key) {
    if (!scriptSrc) {
      return "";
    }
    try {
      return new URL(scriptSrc).searchParams.get(key) || "";
    } catch (_) {
      return "";
    }
  }

  function loadOnce(src) {
    if (!src || loaded[src]) {
      return;
    }
    loaded[src] = true;

    var tag = document.createElement("script");
    tag.src = src;
    tag.defer = true;
    document.head.appendChild(tag);
  }

  var loginBase = getQueryParam("login_base");
  var authSrc = "/public/auth_redirect.js";
  if (loginBase) {
    authSrc += "?login_base=" + encodeURIComponent(loginBase);
  }

  loadOnce(authSrc);
  loadOnce("/public/account_menu_item.js");
})();
