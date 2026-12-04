/**
 * Error messages of the event registration form (T3687).
 *
 * Odoo's website form only outlines invalid fields in red. On the event
 * registration form, each invalid field also gets a short message under it,
 * linked to the field for screen readers, and the page scrolls to the first
 * one. Messages appear after a submit and disappear once the field is fixed.
 */
// Load the website form first: its widget is extended below.
import "@website/snippets/s_website_form/000";
import {_t} from "@web/core/l10n/translation";
import publicWidget from "@web/legacy/js/public/public_widget";

const FORM_ID = "event_registration_form";
const ERROR_CLASS = "o_event_field_error";

function errorMessage(input) {
  if (input.type === "checkbox") {
    return _t("Please tick this box.");
  }
  if (input.type === "file") {
    return _t("Please add a picture.");
  }
  if (input.tagName === "SELECT") {
    return _t("Please choose an option.");
  }
  if (input.value && input.type === "email") {
    return _t("Please enter a valid email address.");
  }
  return _t("Please fill in this field.");
}

/** Where the message goes: under the tick's text, or under the control
 * (after its input group), above the field's help line. */
function placeError(input, errorEl) {
  if (input.type === "checkbox") {
    const label = input.closest(".o_event_check")?.querySelector("label");
    if (label) {
      label.append(errorEl);
      return;
    }
  }
  const control = input.closest(".input-group") || input;
  control.after(errorEl);
}

function clearError(fieldEl) {
  fieldEl.querySelectorAll(`.${ERROR_CLASS}`).forEach((el) => {
    const input = fieldEl.querySelector(`[aria-describedby~="${el.id}"]`);
    if (input) {
      const ids = input
        .getAttribute("aria-describedby")
        .split(" ")
        .filter((id) => id && id !== el.id);
      if (ids.length) {
        input.setAttribute("aria-describedby", ids.join(" "));
      } else {
        input.removeAttribute("aria-describedby");
      }
      input.removeAttribute("aria-invalid");
    }
    el.remove();
  });
}

function showError(fieldEl) {
  const input = fieldEl.querySelector(".s_website_form_input:not([type=hidden])");
  if (!input) {
    return;
  }
  const errorEl = document.createElement("span");
  errorEl.className = `${ERROR_CLASS} d-block`;
  errorEl.id = `${input.id || input.name}_error`;
  errorEl.textContent = errorMessage(input);
  placeError(input, errorEl);
  const describedBy = (input.getAttribute("aria-describedby") || "")
    .split(" ")
    .filter(Boolean);
  input.setAttribute("aria-describedby", [...describedBy, errorEl.id].join(" "));
  input.setAttribute("aria-invalid", "true");
}

publicWidget.registry.s_website_form.include({
  /**
   * @override
   */
  check_error_fields() {
    const valid = this._super(...arguments);
    if (this.el.id === FORM_ID) {
      this._showEventFieldErrors();
    }
    return valid;
  },

  _showEventFieldErrors() {
    const fields = this.el.querySelectorAll(".s_website_form_field");
    fields.forEach(clearError);
    const invalidFields = [...fields].filter((el) =>
      el.classList.contains("o_has_error")
    );
    invalidFields.forEach(showError);
    if (!this._eventErrorListeners) {
      // Clear a field's message as soon as it is corrected
      this._eventErrorListeners = true;
      const onEdit = (ev) => {
        const fieldEl = ev.target.closest(".s_website_form_field");
        if (
          fieldEl &&
          fieldEl.classList.contains("o_has_error") &&
          ev.target.checkValidity() &&
          (ev.target.type !== "checkbox" || !ev.target.required || ev.target.checked)
        ) {
          clearError(fieldEl);
          fieldEl.classList.remove("o_has_error");
          fieldEl
            .querySelectorAll(".is-invalid")
            .forEach((el) => el.classList.remove("is-invalid"));
        }
      };
      this.el.addEventListener("input", onEdit);
      this.el.addEventListener("change", onEdit);
    }
    const first = invalidFields[0];
    if (first) {
      const header = document.querySelector("header#top");
      this.el.style.setProperty(
        "--o-event-header-height",
        `${header ? header.offsetHeight : 0}px`
      );
      const reduceMotion = window.matchMedia(
        "(prefers-reduced-motion: reduce)"
      ).matches;
      first.scrollIntoView({
        behavior: reduceMotion ? "auto" : "smooth",
        block: "start",
      });
      first
        .querySelector(".s_website_form_input:not([type=hidden])")
        ?.focus({preventScroll: true});
    }
  },
});

publicWidget.registry.EventRegistrationChooseOption = publicWidget.Widget.extend({
  selector: `#${FORM_ID}`,

  /**
   * Dropdowns start on an empty "Choose…" option, so that nobody sends the
   * first value of the list by mistake. Runs before the widget that fills
   * in the values of a logged-in visitor.
   */
  start() {
    this.el.querySelectorAll("select.s_website_form_input").forEach((select) => {
      if (select.querySelector("option[value='']")) {
        return;
      }
      const option = document.createElement("option");
      option.value = "";
      option.textContent = _t("Choose…");
      select.prepend(option);
      select.value = "";
    });
    return this._super(...arguments);
  },
});
