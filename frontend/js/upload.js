// Handles resume drag-and-drop, FormData upload, state tracking, and analysis submission
(() => {
  const MAX_FILE_BYTES = 5 * 1024 * 1024;
  let selectedFile = null;

  function showError(message) {
    const box = document.getElementById("form-error");
    if (!message) {
      box.textContent = "";
      box.classList.add("hidden");
      return;
    }
    box.textContent = message;
    box.classList.remove("hidden");
  }

  function setLoading(isLoading, statusText = "Analyzing with Gemini AI...") {
    window.ResumeApp.setState({ isSubmitting: isLoading });

    const btn = document.getElementById("analyze-btn");
    const btnText = btn.querySelector(".btn-text");
    const btnSpinner = btn.querySelector(".spinner");
    const banner = document.getElementById("loading-status");
    const bannerText = document.getElementById("loading-status-text");

    btn.disabled = isLoading;
    btnText.textContent = isLoading ? "Analyzing..." : "Analyze Resume";
    btnSpinner.classList.toggle("hidden", !isLoading);
    banner.classList.toggle("hidden", !isLoading);
    bannerText.textContent = statusText;
  }

  function updateFilePreview(file) {
    showError("");
    const preview = document.getElementById("file-preview");
    const badge = document.getElementById("file-type-badge");
    const nameEl = document.getElementById("file-preview-name");
    const metaEl = document.getElementById("file-preview-meta");

    // Reset stored resume_id whenever the user changes or clears the file
    window.ResumeApp.setState({
      currentResumeId: null,
      currentResumeFilename: null,
    });

    if (!file) {
      selectedFile = null;
      preview.classList.add("hidden");
      return;
    }

    const lower = file.name.toLowerCase();
    if (!lower.endsWith(".pdf") && !lower.endsWith(".docx")) {
      showError("Unsupported file format. Please choose a PDF or DOCX resume.");
      return;
    }

    if (file.size === 0) {
      showError("The selected file is empty.");
      return;
    }

    if (file.size > MAX_FILE_BYTES) {
      showError("File exceeds the 5 MB size limit.");
      return;
    }

    selectedFile = file;
    badge.textContent = lower.endsWith(".pdf") ? "PDF" : "DOCX";
    nameEl.textContent = file.name;
    metaEl.textContent = `${Math.max(1, Math.round(file.size / 1024))} KB • Ready to upload`;
    preview.classList.remove("hidden");
  }

  document.addEventListener("DOMContentLoaded", () => {
    const dropZone = document.getElementById("drop-zone");
    const fileInput = document.getElementById("resume-file");
    const removeBtn = document.getElementById("remove-file-btn");
    const jdInput = document.getElementById("job-description");
    const jdCount = document.getElementById("jd-char-count");
    const form = document.getElementById("analyze-form");

    dropZone.addEventListener("click", () => fileInput.click());
    dropZone.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        fileInput.click();
      }
    });

    fileInput.addEventListener("change", (event) => {
      if (event.target.files?.[0]) {
        updateFilePreview(event.target.files[0]);
      }
    });

    dropZone.addEventListener("dragover", (event) => {
      event.preventDefault();
      dropZone.classList.add("drag-over");
    });

    dropZone.addEventListener("dragleave", () => {
      dropZone.classList.remove("drag-over");
    });

    dropZone.addEventListener("drop", (event) => {
      event.preventDefault();
      dropZone.classList.remove("drag-over");
      if (event.dataTransfer.files?.[0]) {
        updateFilePreview(event.dataTransfer.files[0]);
      }
    });

    removeBtn.addEventListener("click", () => {
      fileInput.value = "";
      updateFilePreview(null);
    });

    jdInput.addEventListener("input", () => {
      jdCount.textContent = `${jdInput.value.length.toLocaleString()} / 15,000`;
    });

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (window.ResumeApp.getState().isSubmitting) {
        return;
      }
      showError("");

      const currentState = window.ResumeApp.getState();
      if (!selectedFile && !currentState.currentResumeId) {
        showError("Please upload a PDF or DOCX resume first.");
        return;
      }

      const jobDescription = jdInput.value.trim();
      if (jobDescription.length < 20) {
        showError("Please enter a job description of at least 20 characters.");
        return;
      }

      const jobTitle = document.getElementById("job-title").value.trim() || null;
      const companyName = document.getElementById("company-name").value.trim() || null;

      try {
        let resumeId = currentState.currentResumeId;

        if (!resumeId) {
          setLoading(true, "Uploading resume and extracting text...");
          const formData = new FormData();
          formData.append("file", selectedFile);

          // Do NOT set Content-Type manually; browser sets multipart boundary automatically
          const uploadRes = await window.ResumeApp.apiFetch("/api/resumes/upload", {
            method: "POST",
            body: formData,
          });

          resumeId = uploadRes.resume_id;
          window.ResumeApp.setState({
            currentResumeId: resumeId,
            currentResumeFilename: uploadRes.filename,
          });
        }

        setLoading(true, "Evaluating resume against job description with Gemini AI...");
        const analysisRes = await window.ResumeApp.apiFetch("/api/analyze", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            resume_id: resumeId,
            job_title: jobTitle,
            company_name: companyName,
            job_description: jobDescription,
          }),
        });

        window.ResumeApp.setState({ currentAnalysisId: analysisRes.analysis_id });
        window.ResumeResults.renderReport(analysisRes);
        window.ResumeApp.switchView("results");
      } catch (err) {
        showError(err.message || "An error occurred during analysis.");
      } finally {
        setLoading(false);
      }
    });
  });
})();
