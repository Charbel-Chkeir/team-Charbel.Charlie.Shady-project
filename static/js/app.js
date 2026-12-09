/*
  app.js -- small improvements on top of the HTML (loaded on every page with
  "defer": it runs after the page's HTML is parsed). The site still works
  without JavaScript; these only make it nicer.

  There is NO inline JavaScript in the templates (no onclick="", no
  onerror=""): everything is attached here with addEventListener. That allows
  a strict Content-Security-Policy (script-src 'self') -- Week 11.
*/

// Tell the CSS that JavaScript is running (used by the mobile menu).
document.documentElement.classList.add("js");


/* 1. Photo fallback -----------------------------------------------------
   If a place photo cannot load (dead link), show "Image unavailable".
   "error" events do not bubble, so we listen in the CAPTURE phase (true). */
function markMissing(img) {
  var box = img.closest(".photo");
  if (box) {
    box.classList.add("is-missing");
  }
}

document.addEventListener("error", function (event) {
  if (event.target.tagName === "IMG") {
    markMissing(event.target);
  }
}, true);

// Images that already failed BEFORE this script ran:
document.querySelectorAll(".photo img").forEach(function (img) {
  if (img.complete && img.naturalWidth === 0) {
    markMissing(img);
  }
});


/* 2. Confirm before destructive actions --------------------------------
   <form data-confirm="Delete this trip?"> asks first; Cancel = not sent. */
document.querySelectorAll("form[data-confirm]").forEach(function (form) {
  form.addEventListener("submit", function (event) {
    if (!window.confirm(form.dataset.confirm)) {
      event.preventDefault();
    }
  });
});


/* 3. Loading state -------------------------------------------------------
   Searching calls external APIs and can take a few seconds. Forms with
   data-loading="Searching…" disable their button and show the text; links
   with data-loading show the progress bar at the top of the page. */
function startLoading() {
  document.body.classList.add("is-loading");
}

document.querySelectorAll("form[data-loading]").forEach(function (form) {
  form.addEventListener("submit", function (event) {
    if (event.defaultPrevented) {
      return;
    }
    var button = event.submitter;
    // Named submit buttons send a value, so keep them enabled until navigation.
    if (button && !button.name) {
      button.dataset.label = button.textContent;
      button.textContent = form.dataset.loading;
      button.disabled = true;
    }
    startLoading();
  });
});

document.querySelectorAll("a[data-loading]").forEach(function (link) {
  link.addEventListener("click", function (event) {
    if (!event.defaultPrevented && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
      startLoading();
    }
  });
});

// Coming back with the browser's Back button can show the page from memory:
// undo the loading state so the button works again.
window.addEventListener("pageshow", function () {
  document.body.classList.remove("is-loading");
  document.querySelectorAll("button[data-label]").forEach(function (button) {
    button.textContent = button.dataset.label;
    button.disabled = false;
    delete button.dataset.label;
  });
});


/* 4. Trip form: add / remove destination rows ---------------------------
   The rows are plain inputs with repeated names (stop_city, stop_start,
   stop_end); the server reads them in order and validates everything again.
   Dates go through window.WanderWiseDates (dates.js, the date picker). */
var dates = window.WanderWiseDates || {           // dates.js missing: plain inputs
  enhance: function () {},
  setValue: function (input, value) { input.value = value || ""; },
  setMin: function (input, value) { input.min = value || ""; }
};
var stopList = document.querySelector("[data-stop-list]");
var addStop = document.querySelector("[data-add-stop]");
var stopTemplate = document.getElementById("stop-row-template");

function renumberStops() {
  var rows = stopList.querySelectorAll(".stop-row");
  rows.forEach(function (row, index) {
    row.querySelector(".stop-letter").textContent = index + 1;
  });
  addStop.disabled = rows.length >= Number(stopList.dataset.max);
}

// In one row, the departure calendar starts at the arrival day; if the
// arrival moves after the departure, the departure is emptied.
function linkRowDates(row) {
  var start = row.querySelector("input[name=stop_start]");
  var end = row.querySelector("input[name=stop_end]");
  dates.setMin(end, start.value);
  start.addEventListener("change", function () {
    dates.setMin(end, start.value);
    if (end.value && start.value && end.value < start.value) {
      dates.setValue(end, "");
    }
  });
}

if (stopList && addStop && stopTemplate) {
  var nextStopId = stopList.children.length + 1;
  stopList.querySelectorAll(".stop-row").forEach(linkRowDates);

  addStop.addEventListener("click", function () {
    var row = stopTemplate.content.firstElementChild.cloneNode(true);
    row.querySelectorAll('input:not([type="hidden"])').forEach(function (input) {
      input.id = input.name + "-" + nextStopId;
      input.closest("label").htmlFor = input.id;
    });
    nextStopId += 1;
    stopList.appendChild(row);
    row.querySelectorAll('input[type="date"]').forEach(dates.enhance);
    // Convenience: the new city starts on the day the previous one ends.
    var departures = stopList.querySelectorAll("input[name=stop_end]");
    var lastDeparture = departures.length > 1 ? departures[departures.length - 2].value : "";
    dates.setValue(row.querySelector("input[name=stop_start]"), lastDeparture);
    linkRowDates(row);
    setupCitySuggest(row.querySelector("[data-city-suggest]"));
    renumberStops();
    row.querySelector("input[name=stop_city]").focus();
  });

  stopList.addEventListener("click", function (event) {
    var button = event.target.closest("[data-remove-stop]");
    if (!button) {
      return;
    }
    if (stopList.querySelectorAll(".stop-row").length > 1) {
      button.closest(".stop-row").remove();       // keep at least one row
    } else {
      // input[name]: the real fields (the picker's readable copies have no name)
      button.closest(".stop-row").querySelectorAll("input[name]").forEach(function (input) {
        dates.setValue(input, "");
      });
    }
    renumberStops();
  });

  renumberStops();
}


/* 5. Mobile menu ------------------------------------------------------- */
var toggle = document.querySelector(".nav-toggle");
if (toggle) {
  var header = toggle.closest(".nav");
  toggle.addEventListener("click", function () {
    var open = header.classList.toggle("open");
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
  });
  header.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && header.classList.contains("open")) {
      header.classList.remove("open");
      toggle.setAttribute("aria-expanded", "false");
      toggle.focus();
    }
  });
}


/* 6. "Add to a trip": show only the days of the chosen trip -------------
   The day menu has one <optgroup> per trip. Without JavaScript every group
   is shown and the server still refuses a day outside the trip. */
document.querySelectorAll("[data-trip-select]").forEach(function (tripSelect) {
  var daySelect = tripSelect.form.querySelector("[data-day-select]");
  if (!daySelect) {
    return;
  }
  function showDaysOfChosenTrip() {
    daySelect.querySelectorAll("optgroup").forEach(function (group) {
      var mine = group.dataset.trip === tripSelect.value;
      group.hidden = !mine;           // hidden: Chrome, Firefox
      group.disabled = !mine;         // disabled: also Safari
    });
    var chosen = daySelect.options[daySelect.selectedIndex];
    if (chosen && chosen.parentElement.disabled) {
      daySelect.value = "";           // a day of another trip -> "No day yet"
    }
  }
  tripSelect.addEventListener("change", showDaysOfChosenTrip);
  showDaysOfChosenTrip();
});


/* 7. "Switch trip" menu: close it when clicking anywhere else ---------- */
document.addEventListener("click", function (event) {
  document.querySelectorAll(".trip-switch[open]").forEach(function (menu) {
    if (!menu.contains(event.target)) {
      menu.open = false;
    }
  });
});


/* 8. City suggestions while typing --------------------------------------
   For every <input data-city-suggest>: after a short pause, ask OUR server
   (/api/cities?q=flor -> app.py -> Open-Meteo) and list up to 6 cities under
   the box. Choosing one fills the city AND the hidden "country" field next
   to it, so the server looks for THAT city (Florence, Italy -- not
   Florence, USA). Typing by hand still works: no suggestion is required.
   Keyboard: Down / Up move, Enter chooses, Esc closes (ARIA "combobox"). */
var suggestBoxes = 0;

function setupCitySuggest(input) {
  if (!input || input.dataset.suggestReady) {
    return;
  }
  input.dataset.suggestReady = "yes";
  var scope = input.closest(".stop-row") || input.form;
  var countryField = scope ? scope.querySelector("input[name=country], input[name=stop_country]") : null;
  suggestBoxes += 1;
  var listId = "city-suggestions-" + suggestBoxes;

  // <span class="suggest-wrap"> <input> <ul list> <span status> </span>
  var wrap = document.createElement("span");
  wrap.className = "suggest-wrap";
  input.parentNode.insertBefore(wrap, input);
  wrap.appendChild(input);
  var list = document.createElement("ul");
  list.id = listId;
  list.className = "suggest-list";
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-label", "Suggested cities");
  list.hidden = true;
  wrap.appendChild(list);
  var status = document.createElement("span");
  status.className = "suggest-status";
  status.setAttribute("role", "status");
  wrap.appendChild(status);

  input.setAttribute("role", "combobox");
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-expanded", "false");
  input.setAttribute("aria-controls", listId);

  var cities = [];
  var active = -1;                 // highlighted suggestion (-1 = none)
  var timer = null;
  var pending = null;              // the request still running, if any
  var chosenText = input.value.trim();   // a city shown when the page opened keeps its country

  function close() {
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    active = -1;
    status.textContent = "";
  }

  function highlight(index) {
    var items = list.children;
    if (items[active]) {
      items[active].setAttribute("aria-selected", "false");
    }
    active = index;
    if (items[active]) {
      items[active].setAttribute("aria-selected", "true");
      input.setAttribute("aria-activedescendant", items[active].id);
      items[active].scrollIntoView({ block: "nearest" });
    }
  }

  function choose(index) {
    var city = cities[index];
    if (!city) {
      return;
    }
    input.value = city.name;
    chosenText = city.name;
    if (countryField) {
      countryField.value = city.country;
    }
    close();
    status.textContent = city.label + " chosen";
  }

  function show(found) {
    cities = found;
    list.textContent = "";                         // remove the old suggestions
    found.forEach(function (city, i) {
      var item = document.createElement("li");
      item.id = listId + "-" + i;
      item.setAttribute("role", "option");
      item.setAttribute("aria-selected", "false");
      // textContent, never innerHTML: a city name can never become HTML/script
      var name = document.createElement("strong");
      name.textContent = city.name;
      var where = document.createElement("small");
      where.textContent = [city.region, city.country_name].filter(Boolean).join(", ");
      item.appendChild(name);
      item.appendChild(where);
      // mousedown (not click): it happens BEFORE the box loses focus
      item.addEventListener("mousedown", function (event) {
        event.preventDefault();
        choose(i);
      });
      list.appendChild(item);
    });
    active = -1;
    if (found.length) {
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
      status.textContent = found.length + " cities suggested, use the arrow keys";
    } else {
      close();
      status.textContent = "No city suggestions. You can still search by name.";
    }
  }

  function ask(text) {
    if (document.activeElement !== input) {
      return;
    }
    var request = new AbortController();
    pending = request;
    status.textContent = "Loading city suggestions…";

    function isCurrent() {
      return pending === request && input.value.trim() === text && document.activeElement === input;
    }

    fetch("/api/cities?q=" + encodeURIComponent(text),
          { signal: request.signal, headers: { Accept: "application/json" } })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("City suggestions unavailable");
        }
        return response.json();
      })
      .then(function (data) {
        if (isCurrent()) {
          show(data.cities || []);
        }
      })
      .catch(function () {
        if (isCurrent()) {
          close();
          status.textContent = "City suggestions unavailable. You can still search by name.";
        }
      });
  }

  input.addEventListener("input", function () {
    var text = input.value.trim();
    if (countryField && text !== chosenText) {
      countryField.value = "";                     // typed by hand: no country any more
    }
    clearTimeout(timer);
    if (pending) {
      pending.abort();
      pending = null;
    }
    close();
    if (text.length < 3) {
      return;
    }
    timer = setTimeout(function () { ask(text); }, 250);   // wait for a pause in typing
  });

  input.addEventListener("keydown", function (event) {
    if (list.hidden) {
      return;
    }
    if (event.key === "ArrowDown") {
      highlight((active + 1) % cities.length);
      event.preventDefault();
    } else if (event.key === "ArrowUp") {
      highlight(active <= 0 ? cities.length - 1 : active - 1);
      event.preventDefault();
    } else if (event.key === "Enter" && active >= 0) {
      choose(active);                              // Enter with nothing highlighted sends the form
      event.preventDefault();
    } else if (event.key === "Escape") {
      close();
      event.preventDefault();
    }
  });

  input.addEventListener("blur", close);
}

document.querySelectorAll("[data-city-suggest]").forEach(setupCitySuggest);


/* 9. Put the cursor where the page was opened (#anchor in the address):
   - #find (the trip page's "🔎 Find a place" button): in the search box;
   - #add-W123 / #item-5 after an error: on the field that was wrong.
   Done after "load": browsers ignore autofocus on pages opened at an
   #anchor, and their own jump to the anchor would undo an earlier focus. */
window.addEventListener("load", function () {
  var target = window.location.hash ? document.getElementById(window.location.hash.slice(1)) : null;
  if (!target) {
    return;
  }
  var field = target.querySelector('[aria-invalid="true"]') ||
              (target.id === "find" ? target.querySelector("input[name=q]") : null);
  if (field) {
    setTimeout(function () {
      field.focus({ preventScroll: true });          // the page is already at the anchor
    }, 0);
  }
});


/* 10. Trip tabs on a phone: the row scrolls sideways, so bring the tab of
   the page being shown into view (e.g. "C Venice" on Venice's page). */
var currentTab = document.querySelector('.trip-tabs a[aria-current="page"]');
if (currentTab) {
  var tabs = currentTab.closest(".trip-tabs");
  tabs.scrollLeft = currentTab.offsetLeft - (tabs.clientWidth - currentTab.offsetWidth) / 2;
}


/* 11. Time menus (the "time_select" macro): grey out the times already used
   that day in the chosen trip -- two places cannot be at the same time.
   The map comes from the page (data-taken, built by app.py taken_times):
     {"<trip>": {"2026-12-16": {"12:30": {"id": 5, "name": "Grand Théâtre"}}}}
   The server refuses a clash anyway (e.g. without JavaScript). */
document.querySelectorAll("[data-time-select]").forEach(function (timeSelect) {
  var holder = timeSelect.closest("[data-taken]");
  var form = timeSelect.form;
  var daySelect = form.querySelector("[name=visit_date]");
  var tripField = form.querySelector("[name=trip_id]");
  if (!holder || !daySelect) {
    return;
  }
  var taken = {};
  try {
    taken = JSON.parse(holder.dataset.taken) || {};
  } catch (e) {
    return;                                   // unreadable data: leave the menu as it is
  }
  // On the trip page, the trip is in the form's address (/trips/<id>/items/...)
  var tripId = tripField ? null : (form.action.match(/\/trips\/(\d+)\//) || [])[1];
  var ownItem = timeSelect.dataset.item || "";

  function refresh() {
    var trip = tripField ? tripField.value : tripId;
    var used = ((taken[trip] || {})[daySelect.value]) || {};
    timeSelect.querySelectorAll("option[value]").forEach(function (option) {
      if (!option.value) {
        return;                               // "No time"
      }
      var other = used[option.value];
      var busy = Boolean(other) && String(other.id) !== ownItem;
      option.disabled = busy;
      option.textContent = option.value + (busy ? " · " + other.name : "");
    });
    var chosen = timeSelect.options[timeSelect.selectedIndex];
    if (chosen && chosen.disabled) {
      timeSelect.value = "";                  // that time is taken on the new day
    }
  }
  daySelect.addEventListener("change", refresh);
  if (tripField) {
    tripField.addEventListener("change", refresh);
  }
  refresh();
});


/* 12. Messages at the top ("Updated ...", "Added ..."): they disappear by
   themselves after a few seconds, or at once with ✕. They wait while the
   mouse is on them or the keyboard is inside them, so they can be read. */
document.querySelectorAll("[data-autohide]").forEach(function (box) {
  var timer = null;
  function remove() {
    box.classList.add("is-leaving");          // fade out (style.css), then remove
    setTimeout(function () { box.remove(); }, 400);
  }
  function start() {
    clearTimeout(timer);
    timer = setTimeout(remove, 5000);
  }
  function pause() {
    clearTimeout(timer);
  }
  box.addEventListener("mouseenter", pause);
  box.addEventListener("mouseleave", start);
  box.addEventListener("focusin", pause);
  box.addEventListener("focusout", start);
  var close = box.querySelector("[data-flash-close]");
  if (close) {
    close.addEventListener("click", remove);
  }
  start();
});
