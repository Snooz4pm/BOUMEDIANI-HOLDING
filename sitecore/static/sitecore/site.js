"use strict";

const menuButton = document.getElementById("menuToggle");
const mobileNavigation = document.getElementById("mobileNav");

if (menuButton && mobileNavigation) {
  menuButton.addEventListener("click", () => {
    const isOpen = mobileNavigation.classList.toggle("open");
    menuButton.setAttribute("aria-expanded", String(isOpen));
    menuButton.setAttribute(
      "aria-label",
      isOpen ? menuButton.dataset.closeLabel : menuButton.dataset.openLabel
    );
    menuButton.textContent = isOpen ? "×" : "☰";
  });
}
