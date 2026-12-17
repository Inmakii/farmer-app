// Field map (Leaflet, vendored in core/vendor/leaflet).
//  - [data-field-map="pick"] in the field form: search for a place or locality,
//    "my location", click the map or drag the marker; latitude and longitude
//    inputs are filled in. Shown only for the "point on a map" method.
//    A click also finds the cadastral parcel there (/geo/parcel-at/, ULDK) and
//    outlines it with its area; "Draw the outline" marks a field that is not one
//    parcel. "Use this area" copies the area into the form and the outline into
//    the hidden boundary input (Field.boundary).
//  - [data-field-map="view"] on the field page: the saved point and outline.
// Tiles: OpenStreetMap and the GUGiK orthophoto (both allowed in the CSP img-src).
(function () {
    "use strict";

    var POLAND = [52.07, 19.48];
    var METHODS_WITH_MAP = ["MAP"];

    function layers(root) {
        // OSM blocks tile requests without a Referer (403 "Access blocked"). The site's
        // Referrer-Policy is same-origin, so the tiles send just the site's origin.
        var map = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
            referrerPolicy: "strict-origin-when-cross-origin",
            maxZoom: 19,
            attribution: "&copy; <a href=\"https://www.openstreetmap.org/copyright\">OpenStreetMap</a>"
        });
        // GUGiK orthophoto as cached WMTS tiles; its EPSG:3857 grid is the usual z/x/y one.
        var photo = L.tileLayer("https://mapy.geoportal.gov.pl/wss/service/PZGIK/ORTO/WMTS/StandardResolution" +
            "?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=ORTOFOTOMAPA&STYLE=default" +
            "&FORMAT=image/jpeg&TILEMATRIXSET=EPSG:3857&TILEMATRIX=EPSG:3857:{z}&TILEROW={y}&TILECOL={x}", {
            maxZoom: 19,
            attribution: "Ortofotomapa &copy; <a href=\"https://www.geoportal.gov.pl/\">GUGiK</a>"
        });
        var named = {};
        named[root.getAttribute("data-label-map") || "Map"] = map;
        named[root.getAttribute("data-label-photo") || "Aerial photo"] = photo;
        return {map: map, photo: photo, named: named};
    }

    function markerIcon(root) {
        return L.icon({
            iconUrl: root.getAttribute("data-icon"),
            iconRetinaUrl: root.getAttribute("data-icon-2x"),
            shadowUrl: root.getAttribute("data-icon-shadow"),
            iconSize: [25, 41],
            iconAnchor: [12, 41],
            shadowSize: [41, 41]
        });
    }

    function parseCoord(value, limit) {
        var number = parseFloat(String(value || "").replace(",", "."));
        return isFinite(number) && Math.abs(number) <= limit ? number : null;
    }

    function createMap(root, center, zoom, options) {
        var canvas = root.querySelector("[data-map-canvas]");
        var tiles = layers(root);
        var map = L.map(canvas, options || {}).setView(center, zoom);
        tiles.map.addTo(map);
        L.control.layers(tiles.named, null, {collapsed: false}).addTo(map);
        return {map: map, tiles: tiles};
    }

    // Area of [[lat, lng], ...] in square metres: the spherical formula of
    // Leaflet.draw, the same as core/services/geometry.py area_m2().
    var EARTH_RADIUS = 6378137;

    function areaM2(points) {
        var total = 0;
        var rad = Math.PI / 180;
        for (var i = 0; i < points.length; i++) {
            var p1 = points[i];
            var p2 = points[(i + 1) % points.length];
            total += (p2[1] - p1[1]) * rad * (2 + Math.sin(p1[0] * rad) + Math.sin(p2[0] * rad));
        }
        return Math.abs(total * EARTH_RADIUS * EARTH_RADIUS / 2);
    }

    function areaHa(points) {
        return Math.round(areaM2(points) / 100) / 100;
    }

    function formatHa(value, root) {
        var lang = document.documentElement.lang || "pl";
        return value.toLocaleString(lang, {minimumFractionDigits: 2, maximumFractionDigits: 2}) + " ha";
    }

    var OUTLINE_STYLE = {color: "#f2c94c", weight: 3, fillColor: "#f2c94c", fillOpacity: 0.18};

    function parseOutline(text) {
        try {
            var points = JSON.parse(text || "null");
            return Array.isArray(points) && points.length >= 3 ? points : null;
        } catch (error) {
            return null;
        }
    }

    function showPhoto(created) {
        if (!created.map.hasLayer(created.tiles.photo)) {
            created.map.removeLayer(created.tiles.map);
            created.tiles.photo.addTo(created.map);
        }
    }

    function initView(root) {
        var lat = parseCoord(root.getAttribute("data-lat"), 90);
        var lng = parseCoord(root.getAttribute("data-lng"), 180);
        var outline = parseOutline(root.getAttribute("data-outline"));
        if ((lat === null || lng === null) && !outline) {
            return;
        }
        var center = lat !== null && lng !== null ? [lat, lng] : outline[0];
        var created = createMap(root, center, 16, {scrollWheelZoom: false});
        showPhoto(created);
        if (outline) {
            var shape = L.polygon(outline, OUTLINE_STYLE).addTo(created.map);
            created.map.fitBounds(shape.getBounds(), {padding: [20, 20], maxZoom: 18});
        }
        if (lat !== null && lng !== null) {
            L.marker([lat, lng], {icon: markerIcon(root), keyboard: false}).addTo(created.map);
        }
    }

    function initPicker(root) {
        var form = root.closest("form");
        if (!form || !form.elements.latitude || !form.elements.longitude) {
            return;
        }
        var latInput = form.elements.latitude;
        var lngInput = form.elements.longitude;
        var method = form.querySelector("select[data-location-method]");
        var status = root.querySelector("[data-map-status]");
        var search = root.querySelector("[data-map-search]");
        var areaInput = form.elements.area_ha;
        var boundaryInput = form.querySelector("[data-field-boundary]");
        var areaBox = root.querySelector("[data-map-area]");
        var areaText = root.querySelector("[data-map-area-text]");
        var useButton = root.querySelector("[data-map-use-area]");
        var drawButton = root.querySelector("[data-map-draw]");
        var finishButton = root.querySelector("[data-map-draw-finish]");
        var clearButton = root.querySelector("[data-map-clear]");
        var created = null;
        var marker = null;
        var shape = null;        // outline shown on the map (parcel, drawn or saved)
        var shapePoints = null;  // its [[lat, lng], ...]
        var drawing = null;      // points while drawing, or null
        var lookupId = 0;

        function say(key, state) {
            if (status) {
                status.textContent = root.getAttribute(key) || "";
                status.setAttribute("data-state", state || "");
            }
        }

        function current() {
            var lat = parseCoord(latInput.value, 90);
            var lng = parseCoord(lngInput.value, 180);
            return lat === null || lng === null ? null : L.latLng(lat, lng);
        }

        function writeInputs(latlng) {
            latlng = latlng.wrap();
            latInput.value = latlng.lat.toFixed(6);
            lngInput.value = latlng.lng.toFixed(6);
            [latInput, lngInput].forEach(function (input) {
                input.dispatchEvent(new Event("input", {bubbles: true}));
                input.dispatchEvent(new Event("change", {bubbles: true}));
            });
        }

        function placeMarker(latlng) {
            if (marker) {
                marker.setLatLng(latlng);
                return;
            }
            marker = L.marker(latlng, {icon: markerIcon(root), draggable: true, autoPan: true})
                .addTo(created.map);
            marker.on("dragend", function () {
                writeInputs(marker.getLatLng());
                say("data-msg-picked");
            });
        }

        function showArea(points, label) {
            if (!areaBox) {
                return;
            }
            if (!points) {
                areaBox.hidden = true;
                return;
            }
            areaText.textContent = label + " " + formatHa(areaHa(points), root);
            areaBox.hidden = false;
            if (useButton) {
                useButton.hidden = areaHa(points) <= 0;
            }
        }

        function setShape(points, label) {
            if (shape) {
                created.map.removeLayer(shape);
                shape = null;
            }
            shapePoints = points;
            if (points) {
                shape = L.polygon(points, OUTLINE_STYLE).addTo(created.map);
            }
            showArea(points, label);
        }

        function useArea() {
            if (!shapePoints) {
                return;
            }
            if (areaInput) {
                areaInput.value = areaHa(shapePoints).toFixed(2);
                areaInput.dispatchEvent(new Event("input", {bubbles: true}));
                areaInput.dispatchEvent(new Event("change", {bubbles: true}));
            }
            if (boundaryInput) {
                boundaryInput.value = JSON.stringify(shapePoints);
            }
            say("data-msg-area-used");
        }

        function lookupParcel(latlng) {
            var url = root.getAttribute("data-parcel-url");
            if (!url) {
                return;
            }
            var request = ++lookupId;
            say("data-msg-parcel-searching");
            fetch(url + "?lat=" + latlng.lat.toFixed(7) + "&lng=" + latlng.lng.toFixed(7), {
                credentials: "same-origin",
                headers: {"Accept": "application/json"}
            })
                .then(function (response) {
                    return response.json().then(function (data) {
                        return {ok: response.ok, data: data};
                    });
                })
                .then(function (answer) {
                    if (request !== lookupId || drawing) {
                        return; // a newer click or drawing took over
                    }
                    var parcel = (answer.data.results || [])[0];
                    if (!answer.ok || answer.data.available === false) {
                        say("data-msg-parcel-unavailable", "error");
                    } else if (!parcel) {
                        setShape(null);
                        say("data-msg-parcel-none");
                    } else {
                        setShape(parcel.outline, root.getAttribute("data-label-parcel") + " " + parcel.id + ":");
                        say("data-msg-parcel-found");
                    }
                })
                .catch(function () {
                    if (request === lookupId) {
                        say("data-msg-parcel-unavailable", "error");
                    }
                });
        }

        function pick(latlng) {
            placeMarker(latlng);
            writeInputs(latlng);
            say("data-msg-picked");
            lookupParcel(latlng);
        }

        // Drawing an outline: each click adds a corner; "Finish" closes it.
        var drawLine = null;

        function drawLabel() {
            return root.getAttribute("data-label-drawn") + ":";
        }

        function startDrawing() {
            lookupId++; // ignore a parcel answer still on its way
            drawing = [];
            setShape(null);
            drawButton.hidden = true;
            finishButton.hidden = false;
            finishButton.disabled = true;
            created.map.getContainer().classList.add("is-drawing");
            say("data-msg-draw");
        }

        function addCorner(latlng) {
            latlng = latlng.wrap();
            drawing.push([latlng.lat, latlng.lng]);
            if (drawLine) {
                created.map.removeLayer(drawLine);
            }
            drawLine = drawing.length >= 3
                ? L.polygon(drawing, OUTLINE_STYLE).addTo(created.map)
                : L.polyline(drawing, OUTLINE_STYLE).addTo(created.map);
            finishButton.disabled = drawing.length < 3;
            if (drawing.length >= 3) {
                showArea(drawing, drawLabel());
                if (useButton) {
                    useButton.hidden = true; // only after "Finish"
                }
            }
        }

        function stopDrawing() {
            var points = drawing;
            drawing = null;
            if (drawLine) {
                created.map.removeLayer(drawLine);
                drawLine = null;
            }
            drawButton.hidden = false;
            finishButton.hidden = true;
            created.map.getContainer().classList.remove("is-drawing");
            return points;
        }

        function finishDrawing() {
            var points = stopDrawing();
            if (points && points.length >= 3) {
                setShape(points, drawLabel());
                say("data-msg-drawn");
            }
        }

        function clearOutline() {
            if (drawing) {
                stopDrawing();
            }
            lookupId++;
            setShape(null);
            if (boundaryInput) {
                boundaryInput.value = "";
            }
            say("data-msg-cleared");
        }

        function ensureMap() {
            if (created) {
                created.map.invalidateSize();
                return;
            }
            var point = current();
            created = createMap(root, point || POLAND, point ? 16 : 6);
            if (point) {
                showPhoto(created);
                placeMarker(point);
            }
            var saved = parseOutline(boundaryInput && boundaryInput.value);
            if (saved) {
                showPhoto(created);
                setShape(saved, root.getAttribute("data-label-saved") + ":");
                created.map.fitBounds(shape.getBounds(), {padding: [20, 20], maxZoom: 18});
            }
            created.map.on("click", function (event) {
                if (drawing) {
                    addCorner(event.latlng);
                } else {
                    pick(event.latlng);
                }
            });
        }

        function update() {
            var show = METHODS_WITH_MAP.indexOf(method ? method.value : "") !== -1;
            root.hidden = !show;
            if (show) {
                ensureMap();
            }
        }

        // Coordinates typed by hand move the marker.
        [latInput, lngInput].forEach(function (input) {
            input.addEventListener("change", function () {
                var point = current();
                if (created && point && (!marker || !marker.getLatLng().equals(point))) {
                    placeMarker(point);
                    created.map.panTo(point);
                }
            });
        });

        function runSearch() {
            var query = search.value.trim();
            if (query.length < 3) {
                search.focus();
                return;
            }
            say("data-msg-searching");
            fetch(root.getAttribute("data-search-url") + "?q=" + encodeURIComponent(query), {
                credentials: "same-origin",
                headers: {"Accept": "application/json"}
            })
                .then(function (response) {
                    return response.json().then(function (data) {
                        return {ok: response.ok, data: data};
                    });
                })
                .then(function (answer) {
                    var found = (answer.data.results || [])[0];
                    if (!answer.ok || answer.data.available === false) {
                        say("data-msg-unavailable", "error");
                    } else if (!found) {
                        say("data-msg-not-found", "error");
                    } else {
                        showPhoto(created);
                        created.map.setView([parseFloat(found.latitude), parseFloat(found.longitude)], found.zoom || 15);
                        say("data-msg-found");
                    }
                })
                .catch(function () {
                    say("data-msg-unavailable", "error");
                });
        }

        if (search) {
            search.addEventListener("keydown", function (event) {
                if (event.key === "Enter") {
                    event.preventDefault(); // Enter here searches; it must not save the form.
                    runSearch();
                }
            });
            root.querySelector("[data-map-search-button]").addEventListener("click", runSearch);
        }

        var locate = root.querySelector("[data-map-locate]");
        if (locate) {
            if (!("geolocation" in navigator)) {
                locate.hidden = true;
            }
            locate.addEventListener("click", function () {
                say("data-msg-locating");
                navigator.geolocation.getCurrentPosition(function (position) {
                    var latlng = L.latLng(position.coords.latitude, position.coords.longitude);
                    showPhoto(created);
                    created.map.setView(latlng, 17);
                    pick(latlng);
                }, function () {
                    say("data-msg-no-location", "error");
                }, {enableHighAccuracy: true, timeout: 15000, maximumAge: 60000});
            });
        }

        if (useButton) {
            useButton.addEventListener("click", useArea);
        }
        if (drawButton && finishButton) {
            drawButton.addEventListener("click", startDrawing);
            finishButton.addEventListener("click", finishDrawing);
        }
        if (clearButton) {
            clearButton.addEventListener("click", clearOutline);
        }
        if (method) {
            method.addEventListener("change", update);
        }
        update();
    }

    function init() {
        if (typeof L === "undefined") {
            return;
        }
        Array.prototype.forEach.call(document.querySelectorAll("[data-field-map]"), function (root) {
            if (root.getAttribute("data-field-map") === "pick") {
                initPicker(root);
            } else {
                initView(root);
            }
        });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
