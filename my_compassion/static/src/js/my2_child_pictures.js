/** @odoo-module **/

/**
 * Pictures page of a sponsored child (templates/pages/my2_child_pictures.xml):
 * child switcher, "Show more pictures" and the full-screen viewer.
 */

import {whenReady} from "@odoo/owl";

whenReady(() => {
  const page = document.querySelector(".my2-child-pictures");
  if (!page) {
    return;
  }

  // Child switcher: load the chosen child's page.
  const select = page.querySelector("#my2PicturesChild");
  if (select) {
    select.addEventListener("change", () => {
      const url = new URL(window.location.href);
      url.searchParams.set("child_id", select.value);
      window.location.href = url.toString();
    });
  }

  const grid = page.querySelector(".my2-pictures-grid");
  if (!grid) {
    return;
  }
  const tiles = [...grid.querySelectorAll(".my2-picture-tile")];
  const perPage = parseInt(grid.dataset.perPage, 10) || 12;

  // Show more: reveal the next page of tiles. Hidden thumbnails are lazy, so
  // they are only fetched once shown.
  const more = page.querySelector(".my2-pictures-more");
  const moreButton = page.querySelector("#my2PicturesMore");
  if (more && moreButton) {
    moreButton.addEventListener("click", (ev) => {
      ev.preventDefault();
      const hidden = tiles.filter((tile) => tile.classList.contains("d-none"));
      hidden.slice(0, perPage).forEach((tile) => tile.classList.remove("d-none"));
      const shown = tiles.length - hidden.length + Math.min(perPage, hidden.length);
      more.querySelector(".my2-pictures-shown").textContent = shown;
      if (shown >= tiles.length) {
        more.remove();
      }
    });
  }

  // Viewer
  const viewer = page.querySelector(".my2-pictures-viewer");
  const image = viewer.querySelector(".my2-pictures-viewer-img");
  const caption = viewer.querySelector(".my2-pictures-viewer-caption");
  const counter = viewer.querySelector(".my2-pictures-viewer-counter");
  const download = viewer.querySelector("#my2PicturesViewerDownload");
  const closeButton = viewer.querySelector(".my2-pictures-viewer-close");
  let current = 0;
  let opener = null;

  function show(index) {
    current = (index + tiles.length) % tiles.length;
    const tile = tiles[current];
    image.src = tile.dataset.url;
    image.alt = [grid.dataset.childName, tile.dataset.date].filter(Boolean).join(", ");
    caption.textContent = [tile.dataset.date, tile.dataset.age]
      .filter(Boolean)
      .join(" · ");
    counter.textContent = `${current + 1} / ${tiles.length}`;
    download.href = tile.dataset.downloadUrl;
  }

  function open(index, trigger) {
    opener = trigger;
    show(index);
    viewer.hidden = false;
    document.body.classList.add("overflow-hidden");
    closeButton.focus();
  }

  function close() {
    viewer.hidden = true;
    image.src = "";
    document.body.classList.remove("overflow-hidden");
    if (opener) {
      opener.focus();
    }
  }

  grid.addEventListener("click", (ev) => {
    const thumb = ev.target.closest(".my2-picture-thumb");
    if (!thumb) {
      return;
    }
    ev.preventDefault();
    const tile = thumb.closest(".my2-picture-tile");
    open(parseInt(tile.dataset.index, 10), thumb);
  });
  closeButton.addEventListener("click", close);
  viewer
    .querySelector(".my2-pictures-viewer-prev")
    .addEventListener("click", () => show(current - 1));
  viewer
    .querySelector(".my2-pictures-viewer-next")
    .addEventListener("click", () => show(current + 1));

  document.addEventListener("keydown", (ev) => {
    if (viewer.hidden) {
      return;
    }
    if (ev.key === "Escape") {
      close();
    } else if (ev.key === "ArrowLeft") {
      show(current - 1);
    } else if (ev.key === "ArrowRight") {
      show(current + 1);
    }
  });

  // Swipe on phones
  let touchX = null;
  viewer.addEventListener(
    "touchstart",
    (ev) => {
      touchX = ev.changedTouches[0].clientX;
    },
    {passive: true}
  );
  viewer.addEventListener("touchend", (ev) => {
    if (touchX === null) {
      return;
    }
    const dx = ev.changedTouches[0].clientX - touchX;
    touchX = null;
    if (Math.abs(dx) > 50) {
      show(dx < 0 ? current + 1 : current - 1);
    }
  });
});
