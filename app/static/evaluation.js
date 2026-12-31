const submissionType = document.getElementById("work_type");
const rubricSelect = document.getElementById("rubric_id");

if (submissionType && rubricSelect) {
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

function nextHalfPoint(current, direction) {
  return direction > 0
    ? (Math.floor(current * 2 + Number.EPSILON) + 1) / 2
    : (Math.ceil(current * 2 - Number.EPSILON) - 1) / 2;
}

function updateGuidance(select) {
  const input = document.getElementById(select.dataset.score);
  const guidance = document.getElementById(select.dataset.guidance);
  const selected = select.selectedOptions[0];
  if (guidance) guidance.textContent = selected?.dataset.description || "";
  if (input && selected?.dataset.high) {
    input.value = selected.dataset.high;
    input.dataset.originalScore = "";
    input.dataset.originalGuidance = "";
    input.setCustomValidity("");
  }
  updateScoreEstimate();
}

document.querySelectorAll(".band-select").forEach((select) => {
  select.addEventListener("change", () => updateGuidance(select));
});

scoreInputs.forEach((input) => {
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      return;
    }
    if (event.key === "ArrowUp" || event.key === "ArrowDown") {
      event.preventDefault();
      const direction = event.key === "ArrowUp" ? 1 : -1;
      const current = Number(input.value) || 0;
      const next = nextHalfPoint(current, direction);
      const min = Number(input.min) || 0;
      const max = Number(input.max);
      input.value = String(Math.max(min, Math.min(max, next)));
      input.dispatchEvent(new Event("input", { bubbles: true }));
    }
  });

  input.addEventListener("input", () => {
    const value = Number(input.value);
    const select = document.querySelector(
      `.band-select[data-score="${input.id}"]`,
    );
    const hasValue = input.value.trim() !== "";
    const unchangedLegacyValue =
      input.dataset.originalScore !== undefined &&
      input.dataset.originalScore !== "" &&
      value === Number(input.dataset.originalScore);
    input.setCustomValidity(
      hasValue &&
      Number.isFinite(value) &&
      !Number.isInteger(value * 2) &&
      !unchangedLegacyValue
        ? "Use increments of 0.5 points."
        : "",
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
      const unchangedLegacyValue =
        input.dataset.originalScore !== undefined &&
        input.dataset.originalScore !== "" &&
        value === Number(input.dataset.originalScore);
      const matching = [...select.options].find((option) => {
        if (!option.dataset.low || !option.dataset.high) return false;
        return unchangedLegacyValue
          ? option.dataset.label === input.dataset.originalGuidance
          : value >= Number(option.dataset.low) && value <= Number(option.dataset.high);
      });
      if (matching) {
        select.value = matching.value;
        const guidance = document.getElementById(select.dataset.guidance);
        if (guidance) guidance.textContent = matching.dataset.description || "";
      } else {
        select.value = "";
        const guidance = document.getElementById(select.dataset.guidance);
        if (guidance) guidance.textContent = "";
      }
    }
    updateScoreEstimate();
  });
});

document.querySelectorAll("[data-score-step]").forEach((button) => {
  button.addEventListener("click", () => {
    const input = document.getElementById(button.dataset.score);
    if (!input) return;
    const current = Number(input.value) || 0;
    const min = Number(input.min) || 0;
    const max = Number(input.max);
    const step = Number(button.dataset.scoreStep);
    input.value = String(Math.max(min, Math.min(max, nextHalfPoint(current, Math.sign(step)))));
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
});

scoreInputs.forEach((input) => {
  if (!input.value.trim()) return;
  const value = Number(input.value);
  const select = document.querySelector(`.band-select[data-score="${input.id}"]`);
  if (!select || !Number.isFinite(value)) return;
  const unchangedLegacyValue =
    input.dataset.originalScore !== undefined &&
    input.dataset.originalScore !== "" &&
    value === Number(input.dataset.originalScore);
  const matching = [...select.options].find((option) => {
    if (!option.dataset.low || !option.dataset.high) return false;
    return unchangedLegacyValue
      ? option.dataset.label === input.dataset.originalGuidance
      : value >= Number(option.dataset.low) && value <= Number(option.dataset.high);
  });
  if (matching) {
    select.value = matching.value;
    const guidance = document.getElementById(select.dataset.guidance);
    if (guidance) guidance.textContent = matching.dataset.description || "";
  }
  input.setCustomValidity(
    !Number.isInteger(value * 2) && !unchangedLegacyValue
      ? "Use increments of 0.5 points."
      : "",
  );
});

updateScoreEstimate();
