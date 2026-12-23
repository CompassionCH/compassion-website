/** @odoo-module **/

/**
 * Handles the pagination and adds filtering arguments in the url for the my2_child_letters.xml page.
 * Used in /templates/pages/my2_child_letters.xml.
 */

import {_t} from "@web/core/l10n/translation";
import {toast} from "@my_compassion/js/toast_service";
import {whenReady} from "@odoo/owl";

whenReady(() => {
  const okBtn = document.getElementById("filterOkBtn");

  // Lazy-load read-letter preview images: promote data-src -> src only when
  // the card nears the viewport, so a page of read letters doesn't fetch N
  // previews at once.
  const lazyPreviews = document.querySelectorAll(".iframe-container img[data-src]");
  if (lazyPreviews.length) {
    if (window.IntersectionObserver) {
      const io = new window.IntersectionObserver(
        (entries, obs) => {
          for (const entry of entries) {
            if (entry.isIntersecting) {
              const el = entry.target;
              el.src = el.dataset.src;
              el.removeAttribute("data-src");
              obs.unobserve(el);
            }
          }
        },
        {rootMargin: "300px"}
      );
      lazyPreviews.forEach((el) => io.observe(el));
    } else {
      lazyPreviews.forEach((el) => {
        el.src = el.dataset.src;
        el.removeAttribute("data-src");
      });
    }
  }

  /**
   * Filtering and pagination reload the whole page, which can take a few
   * seconds on a large mailbox. Show an overlay right away so the sponsor
   * sees something happening instead of an unchanged page.
   */
  let loadingTrigger = null;

  function navigateWithLoading(url, trigger) {
    if (trigger) {
      trigger.disabled = true;
      loadingTrigger = trigger;
    }
    let overlay = document.getElementById("lettersLoadingOverlay");
    if (!overlay) {
      overlay = document.createElement("div");
      overlay.id = "lettersLoadingOverlay";
      overlay.className = "letters-loading-overlay";
      overlay.setAttribute("role", "status");
      overlay.setAttribute("aria-live", "polite");
      overlay.innerHTML =
        '<div class="letters-loading-spinner" aria-label="' +
        _t("Loading") +
        '"></div>';
      document.body.appendChild(overlay);
    }
    overlay.classList.add("is-visible");
    window.location.href = url;
  }

  // Back/forward cache restores the page as it was left: overlay up, button off.
  window.addEventListener("pageshow", (ev) => {
    if (!ev.persisted) {
      return;
    }
    document.getElementById("lettersLoadingOverlay")?.classList.remove("is-visible");
    if (loadingTrigger) {
      loadingTrigger.disabled = false;
      loadingTrigger = null;
    }
  });

  /**
   * A click on a letter card adds "is-opening" (inline in my2_letter_card.xml).
   * The paper leaves the envelope, turns over once and floats above a loading bar.
   * Then it grows to where the PDF viewer, loaded on the same page, shows the
   * letter: no page change, so nothing flashes. Phones can't scroll a PDF inside of
   * a page: there the letter is loaded, then opened from the browser cache (/b2s_image).
   */
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const hasViewer = navigator.pdfViewerEnabled && !window.Capacitor;
  const isDesktop = window.matchMedia("(hover: hover) and (pointer: fine)").matches;
  const EASE_IN_OUT = "cubic-bezier(0.77, 0, 0.175, 1)";
  const TAKE_OFF_DURATION = 900;
  const LANDING_DURATION = 600;
  const CLOSING_DURATION = 500;
  // Size of the paper while the letter loads
  const LOADING_SCALE = 0.5;
  let flight = null;

  function prepareFlight(card) {
    const preview = card.querySelector(".env-letter img");
    const overlay = document.createElement("div");
    overlay.className = "letter-flight";
    overlay.innerHTML =
      '<div class="letter-flight-backdrop"></div>' +
      '<div class="letter-flight-paper"><div class="letter-flight-sheet">' +
      '<div class="letter-flight-side"></div><div class="letter-flight-side"></div>' +
      "</div></div>" +
      '<div class="letter-flight-status" role="status"><span></span>' +
      '<div class="letter-flight-bar"></div></div>' +
      '<button type="button" class="btn-close btn-close-white"></button>';
    overlay.querySelector("[role=status] span").textContent =
      _t("Opening your letter…");
    overlay.querySelector("button").setAttribute("aria-label", _t("Close"));
    overlay.querySelector("button").addEventListener("click", closeLetter);
    overlay.querySelectorAll(".letter-flight-side").forEach((side) => {
      const page = document.createElement(preview?.naturalWidth ? "img" : "div");
      if (preview?.naturalWidth) {
        page.src = preview.src;
        page.alt = "";
      } else {
        page.className = "letter-flight-lines";
      }
      side.appendChild(page);
    });
    document.body.appendChild(overlay);
    flight = {
      card,
      overlay,
      paper: overlay.querySelector(".letter-flight-paper"),
      sheet: overlay.querySelector(".letter-flight-sheet"),
      loading: new window.AbortController(),
    };
    return flight;
  }

  /** Where the paper is in its envelope: on its side, so its height is the width. */
  function envelopeTransform({card, paper}) {
    const from = card.querySelector(".env-letter").getBoundingClientRect();
    const left = paper.offsetLeft + paper.offsetWidth / 2;
    const top = paper.offsetTop + paper.offsetHeight / 2;
    const x = from.left + from.width / 2 - left;
    const y = from.top + from.height / 2 - top;
    const scale = from.width / paper.offsetHeight;
    return `translate(${x}px, ${y}px) rotate(-90deg) scale(${scale})`;
  }

  async function takeOff(current) {
    const {card, overlay, paper, sheet} = current;
    const inEnvelope = envelopeTransform(current);
    const loading = `translate(0px, 0px) rotate(0deg) scale(${LOADING_SCALE})`;
    const bottom = paper.offsetTop + (paper.offsetHeight * (1 + LOADING_SCALE)) / 2;
    overlay.querySelector(".letter-flight-status").style.top = `${bottom + 28}px`;
    card.classList.add("is-flying");
    overlay.classList.add("is-flying");
    if (reducedMotion.matches) {
      paper.style.transform = loading;
      paper.animate({opacity: [0, 1]}, 200);
      return;
    }
    const options = {
      duration: TAKE_OFF_DURATION,
      easing: EASE_IN_OUT,
      fill: "forwards",
    };
    paper.animate({transform: [inEnvelope, loading]}, options);
    const flip = sheet.animate(
      {transform: ["rotateY(0deg)", "rotateY(180deg)"]},
      options
    );
    // Rejected when the letter is closed during the flip
    await flip.finished.catch(() => null);
    if (!current.closing) {
      sheet.animate(
        {translate: ["0px 0px", "0px -20px"]},
        {
          duration: 1400,
          easing: "ease-in-out",
          direction: "alternate",
          iterations: Infinity,
        }
      );
    }
  }

  /** Move the paper from where it is, turned to the given side. */
  function moveTo({paper, sheet}, transform, angle, duration) {
    if (reducedMotion.matches) {
      paper.style.transform = transform;
      return Promise.resolve();
    }
    const options = {duration, easing: EASE_IN_OUT, fill: "forwards"};
    const from = window.getComputedStyle(paper).transform;
    const {transform: turned, translate} = window.getComputedStyle(sheet);
    const matrix = new window.DOMMatrix(turned);
    const side = Math.abs((Math.atan2(-matrix.m13, matrix.m11) * 180) / Math.PI);
    sheet.getAnimations().forEach((animation) => animation.cancel());
    sheet.animate(
      {
        transform: [`rotateY(${side}deg)`, `rotateY(${angle}deg)`],
        translate: [translate === "none" ? "0px 0px" : translate, "0px 0px"],
      },
      options
    );
    return paper.animate({transform: [from, transform]}, options).finished;
  }

  function endFlight() {
    flight?.overlay.remove();
    flight = null;
    document.querySelectorAll(".is-opening").forEach((card) => {
      card.classList.remove("is-opening", "is-flying");
    });
  }

  /** The paper goes back in its envelope. */
  async function foldLetter() {
    const current = flight;
    if (!current || current.closing) {
      return;
    }
    current.closing = true;
    current.loading.abort();
    current.viewer?.remove();
    current.overlay.classList.remove("is-landing");
    current.overlay.classList.add("is-closing");
    await moveTo(current, envelopeTransform(current), 0, CLOSING_DURATION);
    if (current.opened) {
      current.card.querySelector(".my2-envelope").classList.add("already-read");
    }
    endFlight();
  }

  function closeLetter() {
    if (flight?.opened) {
      // Leaves the history entry of the letter, see popstate
      window.history.back();
    } else if (flight && !flight.landing) {
      window.stop();
      foldLetter();
    }
  }
  window.addEventListener("popstate", foldLetter);
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") {
      closeLetter();
    }
  });

  function loadViewer({overlay}, url) {
    const viewer = document.createElement("iframe");
    viewer.className = "letter-flight-viewer";
    viewer.title = _t("Letter preview");
    const loaded = new Promise((resolve) => viewer.addEventListener("load", resolve));
    viewer.src = `${url}#view=Fit&navpanes=0`;
    overlay.classList.add("has-viewer");
    overlay.appendChild(viewer);
    return {viewer, loaded};
  }

  async function loadInCache({loading}, url) {
    try {
      const response = await fetch(url, {signal: loading.signal});
      await response.blob();
    } catch {
      // Not loaded: let the browser open the letter, or show what is wrong
    }
  }

  async function openLetter(card, url) {
    const current = prepareFlight(card);
    let loaded = null;
    if (isDesktop) {
      ({viewer: current.viewer, loaded} = loadViewer(current, url));
    } else {
      loaded = loadInCache(current, url);
    }
    // Time for the paper to leave the envelope, see letter_card.css
    const isRead = card.querySelector(".already-read");
    const delay = reducedMotion.matches ? 0 : isRead ? 250 : 450;
    await new Promise((resolve) => setTimeout(resolve, delay));
    if (current.closing) {
      return;
    }
    await Promise.all([takeOff(current), loaded]);
    if (current.closing) {
      return;
    }
    current.landing = true;
    current.overlay.classList.add("is-landing");
    const fullPage = "translate(0px, 0px) rotate(0deg) scale(1)";
    await moveTo(current, fullPage, 180, LANDING_DURATION);
    if (!current.viewer) {
      window.location.assign(url);
      return;
    }
    current.overlay.classList.add("is-open");
    current.opened = true;
    // The back button closes the letter
    window.history.pushState({letter: url}, "");
  }

  document.querySelectorAll(".js_open_letter").forEach((link) => {
    const card = link.parentElement;
    link.addEventListener("click", (ev) => {
      if (ev.defaultPrevented || !card.classList.contains("is-opening")) {
        return;
      }
      // Without a PDF viewer in the browser (mobile app, some phones) the letter
      // opens outside of this page: only the envelope shows the loading.
      if (hasViewer) {
        ev.preventDefault();
        openLetter(card, link.href);
      } else {
        setTimeout(backFromLetter, 60000);
      }
    });
    // Clicked before this script was loaded: the browser is opening the letter
    if (card.classList.contains("is-opening") && hasViewer) {
      takeOff(prepareFlight(card));
    }
  });

  function backFromLetter() {
    document.querySelectorAll(".is-opening .my2-envelope").forEach((envelope) => {
      envelope.classList.add("already-read");
    });
    endFlight();
  }
  window.addEventListener("pageshow", (ev) => {
    if (ev.persisted) {
      backFromLetter();
    }
  });
  // The mobile app shows the letter in the PDF viewer of the phone
  document.addEventListener("visibilitychange", () => {
    if (window.Capacitor && !document.hidden) {
      backFromLetter();
    }
  });

  // Pagination: Next Page
  document.getElementById("nextPageBtn")?.addEventListener("click", (ev) => {
    const currentUrl = new URL(window.location.href);
    const currentPage = parseInt(currentUrl.searchParams.get("page") || "1", 10);
    currentUrl.searchParams.set("page", currentPage + 1);
    navigateWithLoading(currentUrl.toString(), ev.currentTarget);
  });

  // Pagination: Previous Page
  document.getElementById("prevPageBtn")?.addEventListener("click", (ev) => {
    const currentUrl = new URL(window.location.href);
    const currentPage = parseInt(currentUrl.searchParams.get("page") || "1", 10);
    if (currentPage > 1) {
      currentUrl.searchParams.set("page", currentPage - 1);
      navigateWithLoading(currentUrl.toString(), ev.currentTarget);
    }
  });

  // Apply filters and sorting when OK button is clicked
  if (okBtn) {
    okBtn.addEventListener("click", function () {
      const filterYearFrom = document.getElementById("yearDropdownFrom")?.value || "";
      const filterYearTo = document.getElementById("yearDropdownTo")?.value || "";
      const filterMonthFrom = document.getElementById("monthDropdownFrom")?.value || "";
      const filterMonthTo = document.getElementById("monthDropdownTo")?.value || "";
      const filterUnread = document.querySelector(
        'input[name="unreadOptions"]:checked'
      );

      const sort =
        document.querySelector('input[name="sortOptions"]:checked')?.value || "newest";
      const redirect_child_id =
        document.getElementById("childrenDropdown")?.value || "";
      const selectedType =
        document.querySelector('input[name="type"]:checked')?.value || "";

      const url = new URL(window.location.origin + "/my2/children/letters");
      if (redirect_child_id) url.searchParams.set("child_id", redirect_child_id);
      if (filterYearFrom) url.searchParams.set("year_from", filterYearFrom);
      if (filterYearTo) url.searchParams.set("year_to", filterYearTo);
      if (filterMonthFrom) url.searchParams.set("month_from", filterMonthFrom);
      if (filterMonthTo) url.searchParams.set("month_to", filterMonthTo);
      if (selectedType) url.searchParams.set("type", selectedType);

      url.searchParams.set("sort", sort);
      url.searchParams.set("page", 1);

      if (filterUnread && filterUnread.value === "unread") {
        url.searchParams.set("unread", "true");
      } else {
        url.searchParams.delete("unread");
      }

      navigateWithLoading(url.toString(), okBtn);
    });
  }

  // Share button functionality
  document.querySelectorAll(".js_share_letter").forEach((shareButton) => {
    shareButton.addEventListener("click", function (ev) {
      ev.preventDefault();
      const shareData = {
        title: this.dataset.shareTitle,
        text: this.dataset.shareText,
        url: this.dataset.shareUrl,
      };

      // Ensure the URL exists before proceeding
      if (!shareData.url) {
        console.error("Share URL is not available for this item.");
        toast.error(_t("Sorry, this letter cannot be shared."));
        return;
      }

      // This works only in secure contexts (HTTPS)
      if (navigator.share) {
        try {
          navigator.share(shareData);
          console.log("Letter shared successfully");
        } catch (err) {
          console.error("Share failed:", err.message);
          toast.error(_t("Failed to share letter."));
        }
      } else if (navigator.clipboard) {
        // Fallback for browsers that do not support the Web Share API
        navigator.clipboard
          .writeText(shareData.url)
          .then(() => {
            toast.success(_t("Link copied to clipboard!"));
          })
          .catch((err) => {
            console.error("Could not copy text: ", err);
            toast.error(_t("Failed to copy link."));
          });
      } else {
        // Fallback for browsers that do not support the Web Share API or Clipboard API
        toast.error(
          _t(
            "Sharing is not supported in this browser. Please share your letter manually."
          )
        );
      }
    });
  });
});
