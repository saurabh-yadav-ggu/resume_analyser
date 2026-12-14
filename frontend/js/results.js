// Safely renders analysis results and history using DOM nodes (no innerHTML with untrusted text)
window.ResumeResults = (() => {
  function renderTags(containerId, items, tagClass, emptyText) {
    const container = document.getElementById(containerId);
    container.replaceChildren();

    if (!Array.isArray(items) || !items.length) {
      const span = document.createElement("span");
      span.className = "muted";
      span.textContent = emptyText;
      container.appendChild(span);
      return;
    }

    items.forEach((item) => {
      const tag = document.createElement("span");
      tag.className = `tag ${tagClass}`;
      tag.textContent = String(item);
      container.appendChild(tag);
    });
  }

  function renderList(containerId, items, emptyText) {
    const list = document.getElementById(containerId);
    list.replaceChildren();

    if (!Array.isArray(items) || !items.length) {
      const li = document.createElement("li");
      li.className = "muted";
      li.textContent = emptyText;
      list.appendChild(li);
      return;
    }

    items.forEach((item) => {
      const li = document.createElement("li");
      li.textContent = String(item);
      list.appendChild(li);
    });
  }

  function renderScoreBreakdown(items) {
    const listEl = document.getElementById("res-score-breakdown");
    const chartEl = document.getElementById("res-score-chart");
    listEl.replaceChildren();
    chartEl.replaceChildren();

    if (!Array.isArray(items) || !items.length) {
      const p = document.createElement("p");
      p.className = "muted";
      p.textContent = "No category breakdown available.";
      listEl.appendChild(p);
      return;
    }

    items.forEach((item) => {
      const score = Math.max(0, Math.min(100, Number(item.score) || 0));
      const weightPct = Math.round((Number(item.weight) || 0) * 100);

      // Progress bar item
      const row = document.createElement("div");
      row.className = "breakdown-item";

      const header = document.createElement("div");
      header.className = "breakdown-header";

      const titleSpan = document.createElement("span");
      titleSpan.textContent = `${item.label} `;
      const weightSpan = document.createElement("span");
      weightSpan.className = "breakdown-weight";
      weightSpan.textContent = `(${weightPct}% weight)`;
      titleSpan.appendChild(weightSpan);

      const scoreSpan = document.createElement("span");
      scoreSpan.textContent = `${score}/100`;
      header.append(titleSpan, scoreSpan);

      const track = document.createElement("div");
      track.className = "progress-track";
      const fill = document.createElement("div");
      fill.className = "progress-fill";
      fill.style.width = `${score}%`;
      track.appendChild(fill);

      const note = document.createElement("p");
      note.className = "breakdown-note";
      note.textContent = item.explanation || "";

      row.append(header, track, note);
      listEl.appendChild(row);

      // Vertical bar chart column
      const col = document.createElement("div");
      col.className = "bar-col";

      const valLabel = document.createElement("span");
      valLabel.className = "bar-value";
      valLabel.textContent = `${score}%`;

      const bar = document.createElement("div");
      bar.className = "bar-fill";
      bar.style.height = `${Math.max(4, score * 1.45)}px`;

      const catLabel = document.createElement("span");
      catLabel.className = "bar-label";
      catLabel.textContent = item.label.replace(" & ", " / ");

      col.append(valLabel, bar, catLabel);
      chartEl.appendChild(col);
    });
  }

  function renderPrioritySkills(containerId, matched, missing, missingClass) {
    const container = document.getElementById(containerId);
    container.replaceChildren();

    const matchedList = Array.isArray(matched) ? matched : [];
    const missingList = Array.isArray(missing) ? missing : [];

    if (!matchedList.length && !missingList.length) {
      const span = document.createElement("span");
      span.className = "muted";
      span.textContent = "None specified in job description.";
      container.appendChild(span);
      return;
    }

    matchedList.forEach((skill) => {
      const tag = document.createElement("span");
      tag.className = "tag tag-matched";
      tag.textContent = `✓ ${skill}`;
      container.appendChild(tag);
    });

    missingList.forEach((skill) => {
      const tag = document.createElement("span");
      tag.className = `tag ${missingClass}`;
      tag.textContent = `✕ ${skill}`;
      container.appendChild(tag);
    });
  }

  function renderReport(data) {
    document.getElementById("results-empty").classList.add("hidden");
    document.getElementById("results-content").classList.remove("hidden");

    document.getElementById("res-filename").textContent = data.filename || "Resume";
    const pdfBtn = document.getElementById("download-pdf-btn");
    if (pdfBtn && data.analysis_id) {
      pdfBtn.href = `${window.ResumeApp.API_BASE}/api/analyses/${data.analysis_id}/report`;
    }
    const roleParts = [data.job_title, data.company_name].filter(Boolean);
    const roleLabel = roleParts.length ? roleParts.join(" at ") : "General Role Evaluation";
    const dateLabel = data.created_at ? new Date(data.created_at).toLocaleString() : "";
    document.getElementById("res-meta").textContent = dateLabel
      ? `${roleLabel} • ${dateLabel}${data.cached ? " • Cached" : ""}`
      : roleLabel;

    const score = Math.max(0, Math.min(100, Number(data.match_score) || 0));
    document.getElementById("match-ring").style.setProperty("--pct", String(score));
    document.getElementById("res-match-score").textContent = `${score}%`;

    const labelEl = document.getElementById("res-score-label");
    const labelText = data.score_label || (score >= 75 ? "Strong Match" : score >= 50 ? "Moderate Match" : "Low Match");
    labelEl.textContent = labelText;
    labelEl.className = `match-badge ${
      score >= 75 ? "match-strong" : score >= 50 ? "match-moderate" : "match-low"
    }`;

    document.getElementById("res-disclaimer").textContent = data.score_disclaimer || "";
    document.getElementById("res-summary").textContent = data.summary || "";

    renderScoreBreakdown(data.score_breakdown);
    renderPrioritySkills(
      "res-required-skills",
      data.required_skills_matched,
      data.required_skills_missing,
      "tag-missing"
    );
    renderPrioritySkills(
      "res-preferred-skills",
      data.preferred_skills_matched,
      data.preferred_skills_missing,
      "tag-insufficient"
    );

    renderTags("res-matched-skills", data.matched_skills, "tag-matched", "No matched skills listed.");
    renderTags("res-missing-skills", data.missing_skills, "tag-missing", "No missing skills identified.");
    renderTags(
      "res-insufficient-skills",
      data.insufficient_evidence_skills,
      "tag-insufficient",
      "None flagged."
    );

    renderList("res-experience", data.relevant_experience, "No specific experience highlights.");
    document.getElementById("res-education").textContent =
      data.education_alignment || "No education alignment notes.";
    renderList("res-strengths", data.strengths, "No strengths listed.");
    renderList("res-weaknesses", data.weaknesses, "No weaknesses listed.");
    renderList("res-recommendations", data.recommendations, "No recommendations listed.");
  }

  async function loadHistory() {
    const tbody = document.getElementById("history-tbody");
    const emptyBox = document.getElementById("history-empty");
    const errorBox = document.getElementById("history-error");
    errorBox.classList.add("hidden");

    try {
      const [resumes, analyses] = await Promise.all([
        window.ResumeApp.apiFetch("/api/resumes"),
        window.ResumeApp.apiFetch("/api/analyses"),
      ]);

      tbody.replaceChildren();

      if (!Array.isArray(analyses) || !analyses.length) {
        emptyBox.textContent = Array.isArray(resumes) && resumes.length
          ? `${resumes.length} resume(s) uploaded, no analyses recorded yet.`
          : "No analyses recorded yet. Upload a resume in the Analyzer tab to get started.";
        emptyBox.classList.remove("hidden");
        return;
      }
      emptyBox.classList.add("hidden");

      analyses.forEach((item) => {
        const tr = document.createElement("tr");
        const roleText = [item.job_title, item.company_name].filter(Boolean).join(" • ") || "—";
        const dateText = item.created_at ? new Date(item.created_at).toLocaleString() : "—";

        const tdFile = document.createElement("td");
        tdFile.textContent = item.filename || "unknown";

        const tdRole = document.createElement("td");
        tdRole.textContent = roleText;

        const tdScore = document.createElement("td");
        const scorePill = document.createElement("span");
        scorePill.className = "score-pill";
        scorePill.textContent = `${Math.round(Number(item.match_score) || 0)}%`;
        tdScore.appendChild(scorePill);

        const tdStatus = document.createElement("td");
        tdStatus.textContent = item.status === "completed" ? "Completed" : "Pending";

        const tdDate = document.createElement("td");
        tdDate.textContent = dateText;

        const tdActions = document.createElement("td");
        tdActions.className = "text-right";
        const actionsWrap = document.createElement("div");
        actionsWrap.className = "table-actions";

        const viewBtn = document.createElement("button");
        viewBtn.type = "button";
        viewBtn.className = "btn btn-secondary btn-sm";
        viewBtn.textContent = "View Report";
        viewBtn.addEventListener("click", async () => {
          viewBtn.disabled = true;
          try {
            const detail = await window.ResumeApp.apiFetch(`/api/analyses/${item.analysis_id}`);
            window.ResumeApp.setState({ currentAnalysisId: detail.analysis_id });
            renderReport(detail);
            window.ResumeApp.switchView("results");
          } catch (err) {
            errorBox.textContent = err.message || "Failed to load analysis report.";
            errorBox.classList.remove("hidden");
          } finally {
            viewBtn.disabled = false;
          }
        });

        const deleteBtn = document.createElement("button");
        deleteBtn.type = "button";
        deleteBtn.className = "btn btn-danger-ghost btn-sm";
        deleteBtn.textContent = "Delete";
        deleteBtn.addEventListener("click", async () => {
          if (!window.confirm(`Delete "${item.filename}" and all its analyses?`)) {
            return;
          }
          deleteBtn.disabled = true;
          try {
            await window.ResumeApp.apiFetch(`/api/resumes/${item.resume_id}`, {
              method: "DELETE",
            });
            await loadHistory();
          } catch (err) {
            errorBox.textContent = err.message || "Failed to delete resume.";
            errorBox.classList.remove("hidden");
            deleteBtn.disabled = false;
          }
        });

        actionsWrap.append(viewBtn, deleteBtn);
        tdActions.appendChild(actionsWrap);
        tr.append(tdFile, tdRole, tdScore, tdStatus, tdDate, tdActions);
        tbody.appendChild(tr);
      });
    } catch (err) {
      errorBox.textContent = err.message || "Unable to load analysis history.";
      errorBox.classList.remove("hidden");
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("go-to-analyzer-btn").addEventListener("click", () => {
      window.ResumeApp.switchView("analyzer");
    });
    document.getElementById("new-analysis-btn").addEventListener("click", () => {
      window.ResumeApp.switchView("analyzer");
    });
    document.getElementById("view-history-btn").addEventListener("click", () => {
      window.ResumeApp.switchView("history");
    });
    document.getElementById("refresh-history-btn").addEventListener("click", loadHistory);
  });

  return {
    renderReport,
    loadHistory,
  };
})();
