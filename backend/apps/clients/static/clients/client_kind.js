// Показывает блоки полей только для выбранного типа заказчика.
document.addEventListener("DOMContentLoaded", () => {
  const radios = document.querySelectorAll('input[name="kind"]');
  if (!radios.length) return;
  const gender = document.querySelector(".field-gender");
  function apply() {
    const kind = document.querySelector('input[name="kind"]:checked')?.value || "person";
    document.querySelectorAll('fieldset[class*="kind-"]').forEach((fs) => {
      fs.style.display = fs.classList.contains("kind-" + kind) ? "" : "none";
    });
    if (gender) gender.style.display = kind === "company" ? "none" : "";
  }
  radios.forEach((r) => r.addEventListener("change", apply));
  apply();
});
