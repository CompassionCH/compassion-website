/** @odoo-module **/

/**
 * Handles the selection of template images by adding an ID to the clicked image
 * and removing it from any previously selected image.
 *
 * Is used in /templates/pages/my2_new_letter.xml
 */

import {whenReady} from "@odoo/owl";

whenReady(function () {
  // Open the modal when the select element is clicked
  const trigger = document.getElementById("template-selection");
  if (trigger) {
    trigger.addEventListener("click", function (event) {
      event.preventDefault();
      Modal.getOrCreateInstance(
        document.getElementById("templateSelectionModal")
      ).show();
    });
  }

  // Get all template images
  const templateImages = document.querySelectorAll(".template-image");

  // Add click event listener to each image
  templateImages.forEach((image) => {
    image.addEventListener("click", function () {
      // Get the selected template ID from the data attribute
      const selectedTemplateId = image.getAttribute("data-template-id");
      const selectedTemplateName = image.getAttribute("data-template-name");
      const selectedTemplateImageLink = image.getAttribute("src");

      // Replace the button's label content with the template name selected
      const button_label_element = document.getElementById("template-selection-label");
      button_label_element.textContent = selectedTemplateName;

      // Add or replace the template image
      const targetDiv = document.getElementById("template-reactive-img");

      // CLear the div before rendering the template image
      targetDiv.innerHTML = "";

      // Render the template image
      const img = document.createElement("img");
      img.className = "img-fluid border shadow-sm";
      img.src = selectedTemplateImageLink;
      img.id = "selected-template";
      img.setAttribute("data-template-id", selectedTemplateId);

      targetDiv.appendChild(img);
    });
  });

  // Craft or colouring sheet picker (optional, at most one)
  const craftTrigger = document.getElementById("craft-selection");
  if (craftTrigger) {
    craftTrigger.addEventListener("click", function (event) {
      event.preventDefault();
      Modal.getOrCreateInstance(document.getElementById("craftSelectionModal")).show();
    });
  }
  const craftLabel = document.getElementById("craft-selection-label");
  const craftTarget = document.getElementById("craft-reactive-img");
  const craftLabelEmpty = document.getElementById("craft-label-empty");
  const defaultCraftLabel = craftLabelEmpty ? craftLabelEmpty.textContent : "";
  document.querySelectorAll(".craft-image").forEach((image) => {
    image.addEventListener("click", function () {
      craftLabel.textContent = image.dataset.craftName;
      craftTarget.innerHTML = "";
      const img = document.createElement("img");
      img.className = "img-fluid border shadow-sm";
      img.src = image.getAttribute("src");
      img.id = "selected-craft";
      img.dataset.craftId = image.dataset.craftId;
      craftTarget.appendChild(img);
    });
  });
  document.querySelectorAll(".craft-none").forEach((button) => {
    button.addEventListener("click", function () {
      craftTarget.innerHTML = "";
      craftLabel.textContent = defaultCraftLabel;
    });
  });

  const reminder = document.getElementById("letterReminderModal");
  if (reminder) {
    Modal.getOrCreateInstance(reminder).show();
  }
});
