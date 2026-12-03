"use strict";

const menuButton = document.getElementById("menuToggle");
const mobileNavigation = document.getElementById("mobileNav");

if (menuButton && mobileNavigation) {
  const closeMenu = () => {
    mobileNavigation.classList.remove("open");
    menuButton.setAttribute("aria-expanded", "false");
    menuButton.setAttribute("aria-label", menuButton.dataset.openLabel);
    menuButton.textContent = "☰";
  };

  menuButton.addEventListener("click", () => {
    const isOpen = mobileNavigation.classList.toggle("open");
    menuButton.setAttribute("aria-expanded", String(isOpen));
    menuButton.setAttribute(
      "aria-label",
      isOpen ? menuButton.dataset.closeLabel : menuButton.dataset.openLabel
    );
    menuButton.textContent = isOpen ? "×" : "☰";
    if (isOpen) {
      mobileNavigation.querySelector("a")?.focus();
    }
  });

  mobileNavigation.addEventListener("click", (event) => {
    if (event.target.closest("a")) {
      closeMenu();
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && mobileNavigation.classList.contains("open")) {
      closeMenu();
      menuButton.focus();
    }
  });

  document.addEventListener("click", (event) => {
    if (
      mobileNavigation.classList.contains("open") &&
      !mobileNavigation.contains(event.target) &&
      !menuButton.contains(event.target)
    ) {
      closeMenu();
    }
  });
}

if (
  "IntersectionObserver" in window &&
  !window.matchMedia("(prefers-reduced-motion: reduce)").matches
) {
  const revealObserver = new IntersectionObserver(
    (entries, observer) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      });
    },
    { rootMargin: "0px 0px -8% 0px", threshold: 0.12 }
  );

  document.documentElement.classList.add("motion-ready");
  document.querySelectorAll("[data-reveal]").forEach((element) => {
    revealObserver.observe(element);
  });
}
