/*
  dates.js -- a better date picker for every <input type="date">.

  Why: the browser's own calendar differs from one browser to another. In
  Safari on a Mac, for example, the calendar stays open after you click a
  day, and the date only "takes" when you click outside the box.
  flatpickr (static/vendor/flatpickr, MIT licence, self-hosted for our CSP)
  shows the same calendar everywhere, and it CLOSES as soon as a day is
  clicked.

  - The value sent to the server does not change: "2026-12-07" (Y-m-d).
    The server still validates every date (validators.py).
  - People see a readable date: "Mon 7 Dec 2026".
  - min / max on the <input> (e.g. "no visit date in the future") become
    days you cannot click.
  - On phones, flatpickr keeps the phone's own date wheel (better there).
  - Without JavaScript, or if flatpickr did not load, the normal browser
    date box is used: nothing breaks.

  Other scripts use window.WanderWiseDates (app.js, trip form rows).
*/
(function () {
  "use strict";

  function enhance(input) {
    if (typeof window.flatpickr !== "function" || input._flatpickr) {
      return;                                    // no library, or already done
    }
    var picker = window.flatpickr(input, {
      dateFormat: "Y-m-d",          // what the form sends (unchanged)
      altInput: true,               // a second, readable box is shown instead
      altFormat: "D j M Y",         // "Mon 7 Dec 2026"
      altInputClass: "date-shown",  // the readable box (styled in style.css)
      minDate: input.min || null,
      maxDate: input.max || null,
      locale: { firstDayOfWeek: 1 },   // weeks start on Monday
      monthSelectorType: "static",
      disableMobile: false          // phones: keep their own date wheel
    });
    // The readable box replaces the original one: give it the same
    // error state and placeholder, so the page still says what is wrong.
    var shown = picker.altInput || picker.mobileInput;
    if (shown) {
      if (input.id) {
        shown.id = input.id;
        input.removeAttribute("id");
      }
      ["aria-invalid", "aria-describedby"].forEach(function (name) {
        if (input.hasAttribute(name)) {
          shown.setAttribute(name, input.getAttribute(name));
        }
      });
      shown.placeholder = input.placeholder || "Choose a date";
    }
  }

  // Put a value into a date box, with or without the picker ("" = empty).
  function setValue(input, value) {
    if (input._flatpickr) {
      input._flatpickr.setDate(value || null, false);   // false: no "change" event
    } else {
      input.value = value || "";
    }
  }

  // Change the first day that can be chosen (e.g. departure >= arrival).
  function setMin(input, value) {
    if (input._flatpickr) {
      input._flatpickr.set("minDate", value || null);
    } else {
      input.min = value || "";
    }
  }

  window.WanderWiseDates = { enhance: enhance, setValue: setValue, setMin: setMin };

  // Every date box already on the page (rows added later: app.js calls enhance)
  document.querySelectorAll('input[type="date"]').forEach(function (input) {
    if (!input.closest("template")) {
      enhance(input);
    }
  });
})();
