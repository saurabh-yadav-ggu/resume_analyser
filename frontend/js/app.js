// Core application state, navigation tabs, and Fetch API client
window.ResumeApp = (() => {
  const API_BASE =
    window.location.port === "8000" ? "" : "http://127.0.0.1:8000";

  const state = {
    currentResumeId: null,
    currentResumeFilename: null,
    currentAnalysisId: null,
    isSubmitting: false,
  };

  function getState() {
    return { ...state };
  }

  function setState(patch) {
    Object.assign(state, patch);
  }

  async function apiFetch(path, options = {}) {
    let response;
    try {
      response = await fetch(`${API_BASE}${path}`, options);
    } catch {
      throw new Error(
        "Unable to reach the backend server. Ensure FastAPI is running on http://127.0.0.1:8000."
      );
    }

    if (response.status === 204) {
      return null;
    }

    const contentType = response.headers.get("content-type") || "";
    let payload = null;
    if (contentType.includes("application/json")) {
      try {
        payload = await response.json();
      } catch {
        throw new Error("Received an invalid JSON response from the server.");
      }
    }

    if (!response.ok) {
      let message = `Request failed (${response.status})`;
      if (payload?.error?.message) {
        message = payload.error.message;
      } else if (typeof payload?.detail === "string") {
        message = payload.detail;
      } else if (Array.isArray(payload?.detail)) {
        message = payload.detail.map((item) => item.msg || JSON.stringify(item)).join("; ");
      }
      throw new Error(message);
    }

    if (payload === null) {
      throw new Error("Server returned an unexpected non-JSON response.");
    }

    return payload;
  }

  function switchView(viewName) {
    document.querySelectorAll(".nav-tab").forEach((tab) => {
      const isActive = tab.dataset.view === viewName;
      tab.classList.toggle("active", isActive);
      tab.setAttribute("aria-selected", String(isActive));
    });

    document.querySelectorAll(".view-panel").forEach((panel) => {
      const isMatch = panel.id === `view-${viewName}`;
      panel.classList.toggle("hidden", !isMatch);
      panel.classList.toggle("active", isMatch);
    });

    if (viewName === "history" && window.ResumeResults?.loadHistory) {
      window.ResumeResults.loadHistory();
    }
  }

  async function checkApiHealth() {
    const pill = document.getElementById("api-status");
    try {
      await apiFetch("/");
      pill.textContent = "API Connected";
      pill.className = "status-pill status-ok";
    } catch {
      pill.textContent = "API Offline";
      pill.className = "status-pill status-error";
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll(".nav-tab").forEach((tab) => {
      tab.addEventListener("click", () => switchView(tab.dataset.view));
    });
    checkApiHealth();
  });

  return {
    API_BASE,
    apiFetch,
    getState,
    setState,
    switchView,
  };
})();
