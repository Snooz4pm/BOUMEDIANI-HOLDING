"use strict";

const menuButton = document.getElementById("menuToggle");
const mobileNavigation = document.getElementById("mobileNav");

if (menuButton && mobileNavigation) {
  const closeMenu = () => {
    mobileNavigation.classList.remove("open");
    menuButton.setAttribute("aria-expanded", "false");
  };

  menuButton.addEventListener("click", () => {
    const isOpen = mobileNavigation.classList.toggle("open");
    menuButton.setAttribute("aria-expanded", String(isOpen));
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

document.querySelectorAll(".advisory-option").forEach((option) => {
  option.addEventListener("toggle", () => {
    if (!option.open) return;
    document.querySelectorAll(".advisory-option").forEach((otherOption) => {
      if (otherOption !== option) otherOption.open = false;
    });
  });
});

const openAdvisoryTarget = () => {
  if (!window.location.hash) return;
  const target = document.querySelector(window.location.hash);
  if (target instanceof HTMLDetailsElement && target.classList.contains("advisory-option")) {
    target.open = true;
  }
};

window.addEventListener("hashchange", openAdvisoryTarget);
openAdvisoryTarget();

document.querySelectorAll('input[name="price_on_request"]').forEach((checkbox) => {
  const form = checkbox.closest("form");
  const price = form?.querySelector('input[name="price"]');
  if (!(price instanceof HTMLInputElement)) return;
  const updatePriceState = () => {
    price.disabled = checkbox.checked;
  };
  checkbox.addEventListener("change", updatePriceState);
  updatePriceState();
});

document.querySelectorAll(".upload-control input[type=file]").forEach((input) => {
  const status = document.getElementById(`${input.id}_status`);
  if (!status) return;
  const emptyLabel = status.textContent;
  input.addEventListener("change", () => {
    status.textContent = input.files?.length
      ? Array.from(input.files, (file) => file.name).join(", ")
      : emptyLabel;
  });
});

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
