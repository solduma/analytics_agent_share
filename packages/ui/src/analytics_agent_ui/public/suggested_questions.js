(function () {
  const SOURCE_CLASS = "cl-suggested-questions-source";
  const HIDDEN_CLASS = "cl-suggested-questions-source-hidden";
  const DOCK_CLASS = "cl-suggested-questions-dock";
  const FEEDBACK_SOURCE_CLASS = "cl-feedback-source";
  const FEEDBACK_DOCK_CLASS = "cl-feedback-dock";
  const ACTIONS_CLASS = "cl-suggested-questions-actions";
  const BUTTON_CLASS = "cl-suggested-questions-button";
  const MARKER_TEXT = "[[suggested-questions]]";
  const FEEDBACK_BUTTON_SELECTORS = [
    ".positive-feedback-on",
    ".positive-feedback-off",
    ".negative-feedback-on",
    ".negative-feedback-off",
  ].join(", ");
  const FEEDBACK_BUTTON_MAP = [
    ".positive-feedback-on, .positive-feedback-off",
    ".negative-feedback-on, .negative-feedback-off",
  ];
  let feedbackDockRafPending = false;

  function getComposerAnchor() {
    const textarea =
      document.querySelector("textarea") ||
      document.querySelector('input[type="text"]') ||
      document.querySelector("form textarea");

    if (!textarea) return null;

    let current = textarea.parentElement;
    for (let i = 0; i < 8 && current; i += 1) {
      const hasTextarea = current.querySelector("textarea, input[type='text']");
      const hasButton = current.querySelector("button");
      if (hasTextarea && hasButton) {
        return current;
      }
      current = current.parentElement;
    }

    return textarea.parentElement;
  }

  function removeMarkerText(root) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const textNodes = [];

    while (walker.nextNode()) {
      const node = walker.currentNode;
      if ((node.textContent || "").includes(MARKER_TEXT)) {
        textNodes.push(node);
      }
    }

    textNodes.forEach((node) => {
      node.textContent = (node.textContent || "").replace(MARKER_TEXT, "").trim();
    });
  }

  function findLatestSuggestionSource() {
    const candidates = Array.from(document.querySelectorAll("div, section, article")).filter((node) => {
      const text = (node.textContent || "").trim();
      if (!text.includes(MARKER_TEXT)) return false;

      const buttons = node.querySelectorAll("button");
      if (buttons.length === 0) return false;

      if (node.querySelector("textarea, input[type='text']")) return false;
      return true;
    });

    return candidates
      .sort((a, b) => {
        const aScore = (a.textContent || "").trim().length;
        const bScore = (b.textContent || "").trim().length;
        return aScore - bScore;
      })
      .at(0);
  }

  function decorateSource(source) {
    source.classList.add(SOURCE_CLASS);
    removeMarkerText(source);

    const buttons = Array.from(source.querySelectorAll("button")).filter(
      (button) => (button.textContent || "").trim().length > 0
    );
    if (buttons.length === 0) return [];

    let actions = source.querySelector(`.${ACTIONS_CLASS}`);
    if (!actions) {
      actions = buttons[0].parentElement || source;
      actions.classList.add(ACTIONS_CLASS);
    }

    buttons.forEach((button) => {
      button.classList.add(BUTTON_CLASS);
    });

    return buttons;
  }

  function ensureDock(anchor) {
    const parent = anchor && anchor.parentElement;
    if (!parent) return null;

    let dock = parent.querySelector(`:scope > .${DOCK_CLASS}`);
    if (!dock) {
      dock = document.createElement("div");
      dock.className = DOCK_CLASS;
      parent.insertBefore(dock, anchor);
    } else if (dock.nextSibling !== anchor) {
      parent.insertBefore(dock, anchor);
    }
    return dock;
  }

  function renderDockFromSource(source, anchor) {
    const sourceButtons = decorateSource(source);
    const dock = ensureDock(anchor);
    if (!dock || sourceButtons.length === 0) return;

    const signature = sourceButtons.map((button) => (button.textContent || "").trim()).join("|");
    if (dock.dataset.signature === signature && dock.dataset.sourceId === source.dataset.sourceId) {
      source.classList.add(HIDDEN_CLASS);
      return;
    }

    dock.replaceChildren();
    dock.dataset.signature = signature;
    if (!source.dataset.sourceId) {
      source.dataset.sourceId = String(Date.now()) + Math.random().toString(16).slice(2);
    }
    dock.dataset.sourceId = source.dataset.sourceId;

    sourceButtons.forEach((sourceButton, index) => {
      const dockButton = document.createElement("button");
      dockButton.type = "button";
      dockButton.className = BUTTON_CLASS;
      dockButton.textContent = (sourceButton.textContent || "").trim();
      dockButton.dataset.index = String(index);
      dockButton.addEventListener("click", () => {
        const freshButtons = Array.from(source.querySelectorAll("button")).filter(
          (button) => (button.textContent || "").trim().length > 0
        );
        const targetButton = freshButtons[index];
        if (targetButton) {
          targetButton.click();
        }
      });
      dock.appendChild(dockButton);
    });

    source.classList.add(HIDDEN_CLASS);
  }

  function syncSuggestedQuestions() {
    const source = findLatestSuggestionSource();
    const anchor = getComposerAnchor();
    if (!source || !anchor) return;
    renderDockFromSource(source, anchor);
  }

  function findLatestFeedbackSource() {
    const assistantSteps = Array.from(document.querySelectorAll('[data-step-type="assistant_message"]'));
    const candidates = assistantSteps.filter((step) => step.querySelector(FEEDBACK_BUTTON_SELECTORS));
    return candidates.at(-1) || null;
  }

  function ensureFeedbackDock(anchor) {
    const parent = anchor && anchor.parentElement;
    if (!parent) return null;

    let feedbackDock = parent.querySelector(`:scope > .${FEEDBACK_DOCK_CLASS}`);
    if (!feedbackDock) {
      feedbackDock = document.createElement("div");
      feedbackDock.className = FEEDBACK_DOCK_CLASS;
      parent.insertBefore(feedbackDock, anchor);
    }

    const suggestionDock = parent.querySelector(`:scope > .${DOCK_CLASS}`);
    if (suggestionDock && feedbackDock.previousSibling !== suggestionDock) {
      parent.insertBefore(feedbackDock, suggestionDock.nextSibling);
    } else if (!suggestionDock && feedbackDock.nextSibling !== anchor) {
      parent.insertBefore(feedbackDock, anchor);
    }

    return feedbackDock;
  }

  function renderFeedbackDock(anchor) {
    Array.from(document.querySelectorAll(`.${FEEDBACK_SOURCE_CLASS}`)).forEach((node) => {
      node.classList.remove(HIDDEN_CLASS, FEEDBACK_SOURCE_CLASS);
    });

    const feedbackSource = findLatestFeedbackSource();
    const feedbackDock = ensureFeedbackDock(anchor);
    if (!feedbackSource || !feedbackDock) {
      if (feedbackDock) {
        feedbackDock.replaceChildren();
        delete feedbackDock.dataset.signature;
        delete feedbackDock.dataset.sourceId;
      }
      return;
    }

    const sourceButtons = Array.from(feedbackSource.querySelectorAll(FEEDBACK_BUTTON_SELECTORS));
    if (sourceButtons.length === 0) return;

    const signature = sourceButtons.map((button) => button.outerHTML).join("|");
    if (
      feedbackDock.dataset.signature === signature &&
      feedbackDock.dataset.sourceId === feedbackSource.dataset.sourceId
    ) {
      feedbackSource.classList.add(HIDDEN_CLASS);
      feedbackSource.classList.add(FEEDBACK_SOURCE_CLASS);
      return;
    }

    feedbackDock.replaceChildren();
    feedbackDock.dataset.signature = signature;
    if (!feedbackSource.dataset.sourceId) {
      feedbackSource.dataset.sourceId = String(Date.now()) + Math.random().toString(16).slice(2);
    }
    feedbackDock.dataset.sourceId = feedbackSource.dataset.sourceId;

    sourceButtons.forEach((sourceButton, index) => {
      const dockButton = sourceButton.cloneNode(true);
      dockButton.disabled = sourceButton.disabled;
      dockButton.addEventListener("click", () => {
        const targetSelector = FEEDBACK_BUTTON_MAP[index];
        const targetButton = targetSelector ? feedbackSource.querySelector(targetSelector) : null;
        if (targetButton && !targetButton.disabled) {
          targetButton.click();
        }
      });
      feedbackDock.appendChild(dockButton);
    });

    feedbackSource.classList.add(HIDDEN_CLASS);
    feedbackSource.classList.add(FEEDBACK_SOURCE_CLASS);
  }

  const observer = new MutationObserver(() => {
    if (feedbackDockRafPending) return;
    feedbackDockRafPending = true;
    window.requestAnimationFrame(() => {
      feedbackDockRafPending = false;
      const anchor = getComposerAnchor();
      syncSuggestedQuestions();
      if (anchor) {
        renderFeedbackDock(anchor);
      }
    });
  });

  function start() {
    const anchor = getComposerAnchor();
    syncSuggestedQuestions();
    if (anchor) {
      renderFeedbackDock(anchor);
    }
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      characterData: true,
    });
    window.addEventListener("beforeunload", () => observer.disconnect(), { once: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start, { once: true });
  } else {
    start();
  }
})();
