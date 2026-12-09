/*
  map.js -- draws every <div class="map" data-map='{...}'> with Leaflet.

  The data comes from Flask (Python builds it, Jinja's |tojson writes it into
  the data-map attribute safely):
    {
      "markers": [{"lat": 33.9, "lon": 35.5, "label": "1",
                   "title": "National Museum", "url": "/place/W123",
                   "kind": "place"}, ...],   // kind "stop" = a trip destination
      "route": [[lat, lon], ...],  // optional: a dashed line through these points
                                   //   (a trip's destinations, in travel order)
      "line": true,          // optional: connect ALL the markers in order
      "zoom": 15             // optional: zoom used when there is one marker
    }
  Loaded only on pages that have a map, after leaflet.js (both with "defer").
*/

var TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
var TILE_CREDIT = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

// A numbered pin made with HTML/CSS (no image files needed):
// <span> is the rotated teardrop shape, <b> holds the number (rotated back).
function pinIcon(label, kind) {
  var pin = document.createElement("span");
  var text = document.createElement("b");
  text.textContent = label || "";       // textContent: never interpreted as HTML
  pin.appendChild(text);
  return L.divIcon({
    className: kind === "stop" ? "map-pin map-pin-stop" : "map-pin",
    html: pin.outerHTML,
    iconSize: [30, 30],
    iconAnchor: [15, 30],      // the bottom tip of the pin is on the place
    popupAnchor: [0, -28]
  });
}

// Popup content built with DOM methods, so a place name coming from the API
// can never inject HTML or scripts (XSS) into the page.
function popupContent(marker) {
  if (!marker.url) {
    var strong = document.createElement("strong");
    strong.textContent = marker.title;
    return strong;
  }
  var link = document.createElement("a");
  link.href = marker.url;
  link.textContent = marker.title;
  return link;
}

document.querySelectorAll(".map[data-map]").forEach(function (box) {
  var data = JSON.parse(box.dataset.map);
  var map = L.map(box, { scrollWheelZoom: false });   // page scroll stays normal
  var status = box.querySelector(".map-status");

  var tiles = L.tileLayer(TILE_URL, { maxZoom: 19, attribution: TILE_CREDIT });
  var tileFailed = false;
  tiles.on("loading", function () {
    tileFailed = false;
    status.textContent = "Loading map…";
  });
  tiles.on("tileerror", function () { tileFailed = true; });
  tiles.on("load", function () {
    status.textContent = tileFailed ? "Some map tiles could not load. Place markers are still available." : "";
  });
  tiles.addTo(map);

  var points = [];
  data.markers.forEach(function (m) {
    // Destination pins (kind "stop") are drawn ABOVE place pins: a city's pin
    // sits at its centre, often exactly where its places are.
    L.marker([m.lat, m.lon], { icon: pinIcon(m.label, m.kind), title: m.title, alt: m.title,
                               zIndexOffset: m.kind === "stop" ? 1000 : 0 })
      .bindPopup(popupContent(m))
      .addTo(map);
    points.push([m.lat, m.lon]);
  });

  if (data.route && data.route.length > 1) {
    L.polyline(data.route, { color: "#ff8a65", weight: 3, dashArray: "8 8" }).addTo(map);
  } else if (data.line && points.length > 1) {
    L.polyline(points, { color: "#2e74b5", weight: 3, dashArray: "6 6" }).addTo(map);
  }

  if (points.length === 1) {
    map.setView(points[0], data.zoom || 15);
  } else if (points.length > 1) {
    map.fitBounds(points, { padding: [30, 30], maxZoom: 16 });
  }
});
