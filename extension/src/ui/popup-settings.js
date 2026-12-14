(() => {
    const section = document.getElementById("settings-section");
    const head = section && section.querySelector(".collapse-head");
    if (!head) {
        return;
    }
    head.addEventListener("click", () => {
        section.classList.toggle("collapsed");
    });
})();
