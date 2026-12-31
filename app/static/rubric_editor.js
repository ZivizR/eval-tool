const criterionList = document.getElementById("criterion-editor-list");
const criterionTemplate = document.getElementById("criterion-editor-template");
const addCriterionButton = document.getElementById("add-criterion");

if (criterionList && criterionTemplate && addCriterionButton) {
  addCriterionButton.addEventListener("click", () => {
    const row = criterionTemplate.content.cloneNode(true);
    criterionList.append(row);
    criterionList.lastElementChild
      ?.querySelector('input[name="criterion_category"]')
      ?.focus();
  });

  criterionList.addEventListener("click", (event) => {
    const target = event.target;
    if (!(target instanceof Element) || !target.closest(".remove-criterion")) return;
    const card = target.closest(".criterion-editor-card");
    if (!card) return;
    if (criterionList.children.length === 1) {
      card.querySelectorAll("input, textarea").forEach((field) => {
        field.value = "";
      });
      return;
    }
    card.remove();
  });
}
