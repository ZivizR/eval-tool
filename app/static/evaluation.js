const submissionType = document.getElementById("work_type");
const rubricSelect = document.getElementById("rubric_id");

if (submissionType && rubricSelect) {
  const profiles = document.querySelectorAll("[data-rubric-profile]");

  const updateRubricOptions = () => {
    const type = submissionType.value;
    let firstAvailable = null;
    for (const option of rubricSelect.options) {
      const availableFor = (option.dataset.workTypes || "").split(",");
      option.disabled = !availableFor.includes(type);
      if (!option.disabled && !firstAvailable) firstAvailable = option;
    }

    if (rubricSelect.selectedOptions[0]?.disabled && firstAvailable) {
      rubricSelect.value = firstAvailable.value;
    }
    for (const profile of profiles) {
      profile.classList.toggle(
        "is-selected",
        profile.dataset.rubricProfile === rubricSelect.value,
      );
    }
  };

  submissionType.addEventListener("change", updateRubricOptions);
  rubricSelect.addEventListener("change", updateRubricOptions);
  updateRubricOptions();
}

const scoreInputs = [...document.querySelectorAll(".score-input")];
const scoreEstimate = document.getElementById("score-estimate");

function updateScoreEstimate() {
  if (!scoreEstimate) return;
  const maximum = Number(scoreEstimate.dataset.maximum);
  const totalCriteria = Number(scoreEstimate.dataset.totalCriteria);
  const scoredInputs = scoreInputs.filter((input) => input.value.trim() !== "");
  const earned = scoreInputs.reduce((sum, input) => {
    const value = Number(input.value);
    return sum + (Number.isFinite(value) ? value : 0);
  }, 0);
  const normalized = maximum ? Math.min(100, (earned / maximum) * 100) : 0;
  const rawDisplay = Number.isInteger(earned) ? earned.toFixed(0) : earned.toFixed(2);

  document.getElementById("current-raw").textContent = rawDisplay;
  document.getElementById("current-percent").textContent = normalized.toFixed(1);
  document.getElementById("scored-count").textContent = String(
    totalCriteria - (scoreInputs.length - scoredInputs.length),
  );
  document.getElementById("score-progress").style.width = `${normalized}%`;
}

function updateGuidance(select) {
  const input = document.getElementById(select.dataset.score);
  const guidance = document.getElementById(select.dataset.guidance);
  const selected = select.selectedOptions[0];
  if (guidance) guidance.textContent = selected?.dataset.description || "";
  if (input && selected?.dataset.high) input.value = selected.dataset.high;
  updateScoreEstimate();
}

document.querySelectorAll(".band-select").forEach((select) => {
  select.addEventListener("change", () => updateGuidance(select));
});

scoreInputs.forEach((input) => {
  input.addEventListener("input", () => {
    const value = Number(input.value);
    const select = document.querySelector(
      `.band-select[data-score="${input.id}"]`,
    );
    if (!input.value.trim()) {
      if (select) select.value = "";
      const guidance = select
        ? document.getElementById(select.dataset.guidance)
        : null;
      if (guidance) guidance.textContent = "";
      updateScoreEstimate();
      return;
    }
    if (select && Number.isFinite(value)) {
      const matching = [...select.options].find((option) => {
        if (!option.dataset.low || !option.dataset.high) return false;
        return value >= Number(option.dataset.low) && value <= Number(option.dataset.high);
      });
      if (matching) {
        select.value = matching.value;
        const guidance = document.getElementById(select.dataset.guidance);
        if (guidance) guidance.textContent = matching.dataset.description || "";
      }
    }
    updateScoreEstimate();
  });
});

document.querySelectorAll("[data-score-step]").forEach((button) => {
  button.addEventListener("click", () => {
    const input = document.getElementById(button.dataset.score);
    if (!input) return;
    const value = Number(input.value) || 0;
    const min = Number(input.min) || 0;
    const max = Number(input.max);
    const step = Number(button.dataset.scoreStep);
    input.value = String(Math.max(min, Math.min(max, value + step)));
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
});

scoreInputs.forEach((input) => {
  if (!input.value.trim()) return;
  const value = Number(input.value);
  const select = document.querySelector(`.band-select[data-score="${input.id}"]`);
  if (!select || !Number.isFinite(value)) return;
  const matching = [...select.options].find((option) => {
    if (!option.dataset.low || !option.dataset.high) return false;
    return value >= Number(option.dataset.low) && value <= Number(option.dataset.high);
  });
  if (matching) {
    select.value = matching.value;
    const guidance = document.getElementById(select.dataset.guidance);
    if (guidance) guidance.textContent = matching.dataset.description || "";
  }
});

updateScoreEstimate();
