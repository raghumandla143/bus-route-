document.addEventListener("DOMContentLoaded", () => {
  const sidebar = document.getElementById("sidebar");
  const menuToggle = document.getElementById("menuToggle");
  if (menuToggle) menuToggle.addEventListener("click", () => sidebar.classList.toggle("open"));

  const mapElement = document.getElementById("busMap");
  if (mapElement) initPassengerMap();
  if (document.getElementById("driverMap")) initDriverPanel();
  if (document.getElementById("indiaMap")) initIndiaMap();
  if (document.getElementById("homeMap")) initHomeMap();
  initHomepageBooking();
});

function initHomepageBooking() {
  const tabs = document.querySelectorAll(".booking-tab");
  const ticketForm = document.getElementById("ticketForm");
  const trackForm = document.getElementById("trackForm");
  tabs.forEach(tab => tab.addEventListener("click", () => {
    tabs.forEach(item => item.classList.remove("active"));
    tab.classList.add("active");
    const tracking = tab.dataset.tab === "track";
    if (ticketForm) ticketForm.classList.toggle("d-none", tracking);
    if (trackForm) trackForm.classList.toggle("d-none", !tracking);
  }));
  const journeyDate = document.getElementById("journeyDate");
  if (journeyDate) {
    const today = new Date();
    const localDate = new Date(today.getTime() - today.getTimezoneOffset() * 60000).toISOString().split("T")[0];
    journeyDate.min = localDate;
    journeyDate.value = localDate;
  }
  const swap = document.getElementById("swapCities");
  if (swap && ticketForm) swap.addEventListener("click", () => {
    const fields = ticketForm.querySelectorAll('input[list="premiumCities"]');
    if (fields.length === 2) {
      const value = fields[0].value;
      fields[0].value = fields[1].value;
      fields[1].value = value;
    }
  });
}

function initPassengerMap() {
  const map = L.map("busMap").setView([14.4673, 78.8242], 13);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}", {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    maxZoom: 19
  }).addTo(map);

  const routeData = JSON.parse(document.getElementById("trackingData").textContent);
  let latestData = JSON.parse(document.getElementById("latestData").textContent);
  const busMarkers = {};
  const polylines = {};
  const stopMarkers = {};
  async function fetchRoadRoute(stops) {
    if (!stops || stops.length < 2) return null;
    const coordinates = stops.map(stop => `${stop.Longitude},${stop.Latitude}`).join(";");
    try {
      const response = await fetch(`https://router.project-osrm.org/route/v1/driving/${coordinates}?overview=full&geometries=geojson`);
      if (!response.ok) return null;
      const data = await response.json();
      if (!data.routes || !data.routes[0]) return null;
      return {polyline: data.routes[0].geometry.coordinates.map(pair => [pair[1], pair[0]]),
              distanceMeters: data.routes[0].distance,
              durationSeconds: data.routes[0].duration};
    } catch (error) {
      return null;
    }
  }

  const busIcon = (busNumber) => L.divIcon({
    className: "bus-marker",
    html: `<div style="width:42px;height:42px;border-radius:50%;background:#1769e0;border:3px solid #fff;display:grid;place-items:center;color:#fff;box-shadow:0 5px 14px rgba(0,0,0,.25);font-weight:800;font-size:11px">${busNumber}</div>`,
    iconSize: [42, 42],
    iconAnchor: [21, 21]
  });
  const stopIcon = L.divIcon({
    className: "stop-marker",
    html: '<div style="width:14px;height:14px;border-radius:50%;background:#fff;border:4px solid #1769e0;box-shadow:0 2px 6px rgba(0,0,0,.25)"></div>',
    iconSize: [14, 14],
    iconAnchor: [7, 7]
  });

  routeData.forEach(route => {
    fetchRoadRoute(route.Stops).then(roadRoute => {
      if (!roadRoute) return;
      polylines[route.BusID] = L.polyline(roadRoute.polyline, {
        color: route.Status === "Active" ? "#e51d33" : "#a0aabc",
        weight: 7,
        opacity: 0.9
      }).addTo(map);
    });
    route.Stops.forEach(stop => {
      const key = `${route.BusID}:${stop.Name}`;
      stopMarkers[key] = L.marker([stop.Latitude, stop.Longitude], {icon: stopIcon})
        .bindPopup(`<strong>${stop.Name}</strong><br>${route.Source} → ${route.Destination}`)
        .addTo(map);
    });
  });

  function haversineMeters(lat1, lon1, lat2, lon2) {
    const R = 6371000;
    const p1 = lat1 * Math.PI / 180;
    const p2 = lat2 * Math.PI / 180;
    const dp = (lat2 - lat1) * Math.PI / 180;
    const dl = (lon2 - lon1) * Math.PI / 180;
    const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
    return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }

  function updateBusDetails(route, location) {
    const routeInfo = document.getElementById("routeInfo");
    if (routeInfo) {
      const nearestIndex = route.Stops.reduce((best, stop, index) => {
        if (!location) return best;
        const distance = haversineMeters(location.Latitude, location.Longitude, stop.Latitude, stop.Longitude);
        const bestDistance = haversineMeters(location.Latitude, location.Longitude, route.Stops[best].Latitude, route.Stops[best].Longitude);
        return distance < bestDistance ? index : best;
      }, 0);
      const progress = route.Stops.length > 1 ? Math.round((nearestIndex / (route.Stops.length - 1)) * 100) : 0;
      const stopItems = route.Stops.map((stop, index) =>
        `<li class="${index === nearestIndex ? "current" : ""}"><div><strong>${stop.Name}</strong><span>${stop.City || route.Source}</span></div></li>`
      ).join("");
      const timestamp = location ? new Date(location.TimeStamp) : null;
      const online = timestamp && Number.isFinite(timestamp.getTime()) && (Date.now() - timestamp.getTime()) < 45000;
      routeInfo.innerHTML = `
        <div class="route-info-header">
          <small>${route.RouteID || "BUS ROUTE"}</small>
          <h2>${route.Source} → ${route.Destination}</h2>
          <p>Bus ${route.BusNumber}</p>
        </div>
        <div class="route-progress" title="${progress}% of route"><span style="width:${progress}%"></span></div>
        <div class="route-live-card">
          <strong>${online ? "On the move" : "Location unavailable"}</strong>
          <span>${location ? `Speed ${Number(location.Speed || 0)} km/h · Last update ${timestamp.toLocaleTimeString([], {hour:"2-digit", minute:"2-digit"})}` : "Waiting for authorized GPS"}</span>
        </div>
        <ol class="route-stops">${stopItems}</ol>`;
    }
    if (!location) {
      document.getElementById("mapDetails").innerHTML =
        `<span>Selected bus</span><strong>Bus ${route.BusNumber}</strong><small>GPS offline - no location data</small>`;
      return;
    }
    let nearest = null;
    let nearestDistance = Infinity;
    route.Stops.forEach(stop => {
      const distance = haversineMeters(location.Latitude, location.Longitude, stop.Latitude, stop.Longitude);
      if (distance < nearestDistance) {
        nearest = stop;
        nearestDistance = distance;
      }
    });
    const speed = Number(location.Speed || 0);
    const eta = speed > 0 ? Math.max(1, Math.round(nearestDistance / 1000 / speed * 60)) : null;
    const heading = Number(location.Heading || 0);
    const timestamp = new Date(location.TimeStamp);
    const online = Number.isFinite(timestamp.getTime()) && (Date.now() - timestamp.getTime()) < 45000;
    document.getElementById("mapDetails").innerHTML =
      `<span>${online ? "GPS online" : "GPS offline"} · ${location.Source === "simulation" ? "Simulation mode" : "Device GPS"}</span>
       <strong>Bus ${route.BusNumber}</strong>
       <small>Nearest: ${nearest ? nearest.Name : "Unavailable"} · ${Math.round(nearestDistance)} m
       <br>Speed: ${speed} km/h · Heading: ${heading}° · ETA: ${eta ? eta + " min" : "Unavailable"}
       <br>Last update: ${Number.isFinite(timestamp.getTime()) ? timestamp.toLocaleString() : "Unavailable"}</small>`;
  }

  async function refreshLocations(initial = false) {
    try {
      const response = await fetch("/api/v1/buses");
      if (!response.ok) throw new Error("Unable to refresh bus locations");
      const buses = await response.json();
      buses.forEach(bus => {
        latestData[bus.bus_id] = bus.location;
        const item = document.querySelector(`[data-bus="${bus.bus_id}"]`);
        if (item) item.dataset.lat = bus.location ? bus.location.Latitude : "";
        if (item) item.dataset.lng = bus.location ? bus.location.Longitude : "";
        if (!bus.location) return;
        const route = routeData.find(value => value.BusID === bus.bus_id);
        if (!route) return;
        const latLng = [bus.location.Latitude, bus.location.Longitude];
        if (busMarkers[bus.bus_id]) {
          busMarkers[bus.bus_id].setLatLng(latLng);
        } else {
          busMarkers[bus.bus_id] = L.marker(latLng, {icon: busIcon(bus.bus_number)})
            .bindPopup(`<strong>Bus ${bus.bus_number}</strong><br>${route.Source} → ${route.Destination}`)
            .addTo(map);
        }
        if (item && item.classList.contains("selected")) updateBusDetails(route, bus.location);
      });
    } catch (error) {
      console.warn(error);
    }
  }

  document.querySelectorAll(".bus-list-item").forEach(item => {
    item.addEventListener("click", () => {
      document.querySelectorAll(".bus-list-item").forEach(el => {
        el.classList.remove("selected");
        el.style.background = "";
      });
      item.classList.add("selected");
      item.style.background = "#f1f6ff";
      const lat = parseFloat(item.dataset.lat);
      const lng = parseFloat(item.dataset.lng);
      const route = routeData.find(value => value.BusID === item.dataset.bus);
      if (!route) return;
      if (polylines[route.BusID]) {
        map.fitBounds(polylines[route.BusID].getBounds(), {padding: [35, 35]});
      } else {
        map.fitBounds(route.Stops.map(stop => [stop.Latitude, stop.Longitude]), {padding: [35, 35]});
      }
      if (Number.isFinite(lat) && Number.isFinite(lng)) {
        map.flyTo([lat, lng], 15);
      }
      const location = latestData[item.dataset.bus];
      updateBusDetails(route, location);
    });
  });

  const busSearch = document.getElementById("busSearch");
  if (busSearch) {
    busSearch.addEventListener("input", () => {
      const query = busSearch.value.trim().toLowerCase();
      let visible = 0;
      document.querySelectorAll(".bus-list-item").forEach(item => {
        const matches = item.dataset.search.toLowerCase().includes(query);
        item.hidden = !matches;
        if (matches) visible += 1;
      });
      const count = document.getElementById("busCount");
      if (count) count.textContent = visible;
    });
  }

  const resetRoute = document.getElementById("resetRoute");
  if (resetRoute) {
    resetRoute.addEventListener("click", () => {
      const selected = document.querySelector(".bus-list-item.selected");
      if (!selected) return;
      const route = routeData.find(value => value.BusID === selected.dataset.bus);
      if (!route) return;
      if (polylines[route.BusID]) {
        map.fitBounds(polylines[route.BusID].getBounds(), {padding: [35, 35]});
      } else {
        map.fitBounds(route.Stops.map(stop => [stop.Latitude, stop.Longitude]), {padding: [35, 35]});
      }
    });
  }

  const refreshButton = document.getElementById("refreshLocations");
  if (refreshButton) refreshButton.addEventListener("click", () => {
    refreshLocations(true);
    const updated = document.getElementById("trackingUpdated");
    if (updated) updated.innerHTML = '<i class="fa-solid fa-clock"></i> Refreshed just now';
  });
  refreshLocations(true);
  setInterval(() => refreshLocations(false), 7000);

  const firstBus = document.querySelector(".bus-list-item");
  if (firstBus) firstBus.click();
}

function initHomeMap() {
  const element = document.getElementById("homeMap");
  const status = document.getElementById("homeMapStatus");
  let center = {lat: 17.6868, lng: 83.2185};
  let googleMap = null;
  let leafletMap = null;
  let googleMarkers = [];
  let leafletMarkers = L.layerGroup();
  let googleTrafficLayer = null;

  function setStatus(message) {
    if (status) status.textContent = message;
  }

  function startLeaflet() {
    leafletMap = L.map("homeMap").setView([center.lat, center.lng], 11);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}", {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      maxZoom: 19
    }).addTo(leafletMap);
    leafletMarkers.addTo(leafletMap);
    setStatus("OpenStreetMap live map active.");
  }

  function loadAuthorizedBuses() {
    fetch("/api/v1/buses/live")
      .then(response => response.ok ? response.json() : null)
      .then(payload => {
        if (!payload) return;
        if (googleMap) {
          googleMarkers.filter(marker => marker.dataset === "live").forEach(marker => marker.setMap(null));
        } else if (leafletMap) {
          leafletMarkers.clearLayers();
        }
        payload.buses.forEach(bus => {
          const location = bus.location;
          if (!location) return;
          if (googleMap) {
            const marker = new google.maps.Marker({
              map: googleMap,
              position: {lat: location.Latitude, lng: location.Longitude},
              icon: {
                path: google.maps.SymbolPath.CIRCLE,
                scale: 8,
                fillColor: "#1769e0",
                fillOpacity: 1,
                strokeColor: "#fff",
                strokeWeight: 3
              },
              title: `Authorized live bus ${bus.bus_number}`
            });
            marker.dataset = "live";
            marker.addListener("click", () => {
              new google.maps.InfoWindow({
                content: `<strong>Bus ${escapeHomeHtml(bus.bus_number)}</strong><br>${escapeHomeHtml(bus.origin)} → ${escapeHomeHtml(bus.destination)}<br>Next: ${escapeHomeHtml(bus.nearest_stop || "Unavailable")}<br>LIVE GPS`
              }).open({map: googleMap, anchor: marker});
            });
            googleMarkers.push(marker);
          } else if (leafletMap) {
            L.circleMarker([location.Latitude, location.Longitude], {radius: 8, color: "#fff", weight: 3, fillColor: "#1769e0", fillOpacity: 1})
              .bindPopup(`<strong>Authorized live bus ${escapeHomeHtml(bus.bus_number)}</strong><br>${escapeHomeHtml(bus.origin)} → ${escapeHomeHtml(bus.destination)}<br>LIVE GPS`)
              .addTo(leafletMarkers);
          }
        });
        if (payload.count === 0) setStatus("No authorized live GPS locations are currently available.");
        else setStatus(`${payload.count} authorized live bus location(s)`);
      })
      .catch(() => setStatus("Live bus status could not be loaded."));
  }

  function escapeHomeHtml(value) {
    const element = document.createElement("div");
    element.textContent = value == null ? "" : value;
    return element.innerHTML;
  }

  async function loadNearby(category) {
    if (!navigator.geolocation) {
      setStatus("GPS permission is unavailable in this browser.");
      return;
    }
    setStatus("Locating your position…");
    navigator.geolocation.getCurrentPosition(async position => {
      center = {lat: position.coords.latitude, lng: position.coords.longitude};
      if (googleMap) googleMap.setCenter(center);
      if (leafletMap) leafletMap.flyTo([center.lat, center.lng], 14);
      setStatus(`Location available · GPS accuracy ${Math.round(position.coords.accuracy)} m`);
      if (category) {
        const placeType = category === "bus" ? "transit_station" : "restaurant";
        try {
          const response = await fetch(`/api/v1/places/nearby?latitude=${center.lat}&longitude=${center.lng}&radius=5000&type=${placeType}`);
          const payload = await response.json();
          if (!response.ok) throw new Error(payload.error || "Nearby search unavailable");
          setStatus(`${payload.count} nearby ${category === "bus" ? "bus/transit" : "restaurant"} place(s)`);
          payload.places.slice(0, 30).forEach(place => {
            if (!place.latitude || !place.longitude) return;
            if (googleMap) {
              const marker = new google.maps.Marker({
                map: googleMap,
                position: {lat: place.latitude, lng: place.longitude},
                title: place.name
              });
              googleMarkers.push(marker);
            } else if (leafletMap) {
              L.marker([place.latitude, place.longitude]).bindPopup(`<strong>${escapeHomeHtml(place.name)}</strong><br>${escapeHomeHtml(place.address || "Address unavailable")}`).addTo(leafletMarkers);
            }
          });
        } catch (error) {
          setStatus(error.message);
        }
      }
    }, error => {
      const messages = {1: "Permission Denied", 2: "Location Unavailable", 3: "Location request timed out"};
      setStatus(messages[error.code] || "Location unavailable");
    }, {enableHighAccuracy: true, timeout: 15000, maximumAge: 5000});
  }

  startLeaflet();
  loadAuthorizedBuses();

  const myLocation = document.getElementById("homeMyLocation");
  if (myLocation) myLocation.addEventListener("click", () => loadNearby(""));
  const busStops = document.getElementById("homeNearbyStops");
  if (busStops) busStops.addEventListener("click", () => loadNearby("bus"));
  const food = document.getElementById("homeNearbyFood");
  if (food) food.addEventListener("click", () => loadNearby("food"));
  const traffic = document.getElementById("homeTraffic");
  if (traffic) traffic.addEventListener("click", () => {
    setStatus("Live road traffic is not provided by OpenStreetMap tiles.");
  });
}

function initIndiaMap() {
  const map = L.map("indiaMap").setView([20.5937, 78.9629], 5);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}", {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    maxZoom: 19
  }).addTo(map);

  const poiLayer = L.layerGroup().addTo(map);
  let cityMarker = null;
  let selectedCategories = new Set();
  const googleMapsEnabled = false;

  fetch("/api/v1/map/boundaries")
    .then(response => response.ok ? response.json() : null)
    .then(boundaries => {
      if (!boundaries) return;
      Promise.all([
        fetch(boundaries.india_states).then(response => response.ok ? response.json() : null),
        fetch(boundaries.india_districts).then(response => response.ok ? response.json() : null)
      ]).then(([states, districts]) => {
        if (states) {
          L.geoJSON(states, {
            style: {color: "#60758b", weight: 1, opacity: 0.55, fillColor: "#eef4f8", fillOpacity: 0.08},
            onEachFeature(feature, layer) {
              const name = feature.properties.shapeName || feature.properties.NAME_1 ||
                           feature.properties.name || feature.properties.NAME || "State";
              layer.bindTooltip(name, {sticky: true});
            }
          }).addTo(map);
        }
        if (districts) {
          const apDistricts = {
            type: "FeatureCollection",
            features: districts.features.filter(feature => {
              const properties = feature.properties || {};
              const text = Object.values(properties).join(" ").toLowerCase();
              return text.includes("andhra pradesh") || text.includes("andhra");
            })
          };
          if (apDistricts.features.length) {
            L.geoJSON(apDistricts, {
              style: {color: "#1769e0", weight: 1.2, opacity: 0.75, fillColor: "#70a8f7", fillOpacity: 0.12},
              onEachFeature(feature, layer) {
                const name = feature.properties.shapeName || feature.properties.NAME_2 ||
                             feature.properties.name || feature.properties.NAME || "District";
                layer.bindTooltip(name, {sticky: true});
              }
            }).addTo(map);
          }
        }
      }).catch(() => {});
    })
    .catch(() => {});

  function setLocation(latitude, longitude, zoom) {
    map.flyTo([latitude, longitude], zoom);
  }

  async function searchPlaces(query) {
    if (!query || query.trim().length < 2) return;
    const list = document.getElementById("placeList");
    list.innerHTML = '<p class="text-secondary small">Searching verified place data…</p>';
    try {
      let places = [];
      let response;
      if (googleMapsEnabled) {
        response = await fetch(`/api/v1/places/search?${new URLSearchParams({q: query})}`);
        const payload = await response.json();
        if (!response.ok) throw new Error(payload.error || "Search failed");
        places = payload.places;
      } else {
        response = await fetch(`/api/v1/map/search?${new URLSearchParams({q: query})}`);
        places = await response.json();
        if (!response.ok) throw new Error(places.error || "Search failed");
      }
      list.innerHTML = "";
      places.forEach(place => {
        const button = document.createElement("button");
        button.className = "place-result";
        button.innerHTML = `<strong>${escapeHtml(place.name)}</strong><span>${place.category || "location"} · ${place.latitude.toFixed(5)}, ${place.longitude.toFixed(5)}</span>`;
        button.addEventListener("click", () => {
          setLocation(place.latitude, place.longitude, 14);
          if (cityMarker) cityMarker.remove();
          cityMarker = L.marker([place.latitude, place.longitude]).addTo(map).bindPopup(escapeHtml(place.name)).openPopup();
        });
        list.appendChild(button);
      });
    } catch (error) {
      list.innerHTML = `<p class="text-danger small">${escapeHtml(error.message)}</p>`;
    }
  }

  function escapeHtml(value) {
    const element = document.createElement("div");
    element.textContent = value == null ? "" : value;
    return element.innerHTML;
  }

  async function loadPoi() {
    if (!selectedCategories.size) return;
    const center = map.getCenter();
    const radius = Math.round(Math.min(25000, Math.max(250, map.distance(map.getBounds().getSouthWest(), map.getBounds().getNorthEast()) * 0.18)));
    const list = document.getElementById("placeList");
    list.innerHTML = '<p class="text-secondary small">Loading permitted place data…</p>';
    poiLayer.clearLayers();
    try {
      let payload;
      if (googleMapsEnabled) {
        const googleTypeByCategory = {
          transport: "transit_station",
          food: "restaurant",
          facilities: "hospital",
          other: "tourist_attraction"
        };
        const categoryResults = [];
        for (const category of selectedCategories) {
          const params = new URLSearchParams({
            latitude: center.lat,
            longitude: center.lng,
            radius: Math.min(radius, 50000),
            type: googleTypeByCategory[category] || "point_of_interest"
          });
          const response = await fetch(`/api/v1/places/nearby?${params}`);
          const categoryPayload = await response.json();
          if (response.ok) categoryResults.push(...categoryPayload.places);
        }
        const unique = new Map();
        categoryResults.forEach(place => unique.set(place.place_id, place));
        payload = {places: Array.from(unique.values())};
      } else {
        const response = await fetch("/api/v1/map/poi", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({
            latitude: center.lat,
            longitude: center.lng,
            radius,
            categories: Array.from(selectedCategories)
          })
        });
        payload = await response.json();
        if (!response.ok) throw new Error(payload.error || "Unable to load places");
      }
      list.innerHTML = "";
      payload.places.forEach(place => {
        const marker = L.marker([place.latitude, place.longitude]).addTo(poiLayer);
        const address = place.address ? `<br>${escapeHtml(place.address)}` : "";
        marker.bindPopup(`<strong>${escapeHtml(place.name)}</strong><br>${escapeHtml(place.category)} · ${escapeHtml(place.type)}${address}<br><small>${place.latitude.toFixed(5)}, ${place.longitude.toFixed(5)}</small>`);
        const button = document.createElement("button");
        button.className = "place-result";
        button.innerHTML = `<strong>${escapeHtml(place.name)}</strong><span>${escapeHtml(place.category)} · ${place.address ? escapeHtml(place.address) : place.latitude.toFixed(5) + ", " + place.longitude.toFixed(5)}</span>`;
        button.addEventListener("click", () => {
          setLocation(place.latitude, place.longitude, 16);
          marker.openPopup();
        });
        list.appendChild(button);
      });
      if (!payload.places.length) list.innerHTML = '<p class="text-secondary small">No mapped places found in this area.</p>';
    } catch (error) {
      list.innerHTML = `<p class="text-danger small">${escapeHtml(error.message)}</p>`;
    }
  }

  document.getElementById("citySelect").addEventListener("change", event => {
    const [latitude, longitude, zoom] = event.target.value.split(",").map(Number);
    setLocation(latitude, longitude, zoom);
  });

  const searchInput = document.getElementById("mapSearch");
  searchInput.addEventListener("keydown", event => {
    if (event.key === "Enter") {
      event.preventDefault();
      searchPlaces(searchInput.value);
    }
  });
  document.querySelectorAll(".poi-filter").forEach(button => {
    button.addEventListener("click", () => {
      const category = button.dataset.category;
      if (selectedCategories.has(category)) {
        selectedCategories.delete(category);
        button.classList.remove("active");
      } else {
        selectedCategories.add(category);
        button.classList.add("active");
      }
      loadPoi();
    });
  });

  const myLocationButton = document.getElementById("myLocation");
  if (myLocationButton) myLocationButton.addEventListener("click", () => {
    const list = document.getElementById("placeList");
    if (!navigator.geolocation) {
      list.innerHTML = '<p class="text-danger small">Geolocation is not supported by this browser.</p>';
      return;
    }
    list.innerHTML = '<p class="text-secondary small">Locating. GPS permission is required.</p>';
    navigator.geolocation.getCurrentPosition(position => {
      const latitude = position.coords.latitude;
      const longitude = position.coords.longitude;
      setLocation(latitude, longitude, 14);
      if (cityMarker) cityMarker.remove();
      cityMarker = L.circleMarker([latitude, longitude], {
        radius: 8,
        color: "#1769e0",
        fillColor: "#2980ff",
        fillOpacity: 0.9
      }).addTo(map).bindPopup(`Location Available<br>GPS accuracy: ${Math.round(position.coords.accuracy)} m`).openPopup();
      list.innerHTML = `<p class="text-success small">Location Available · Accuracy ${Math.round(position.coords.accuracy)} m</p>`;
    }, error => {
      const messages = {
        1: "Permission Denied",
        2: "Location Unavailable",
        3: "Location request timed out"
      };
      list.innerHTML = `<p class="text-danger small">${messages[error.code] || "Location unavailable"}.</p>`;
    }, {enableHighAccuracy: true, timeout: 15000, maximumAge: 5000});
  });

  const clearButton = document.getElementById("clearMapFilters");
  if (clearButton) clearButton.addEventListener("click", () => {
    selectedCategories.clear();
    poiLayer.clearLayers();
    document.querySelectorAll(".poi-filter").forEach(button => button.classList.remove("active"));
    document.getElementById("placeList").innerHTML = '<p class="text-secondary small">Filters cleared.</p>';
  });

  const fullscreenButton = document.getElementById("fullscreenMap");
  if (fullscreenButton) fullscreenButton.addEventListener("click", () => {
    const mapPanel = document.querySelector(".india-map-layout");
    if (mapPanel && mapPanel.requestFullscreen) {
      mapPanel.requestFullscreen();
    }
  });
  setLocation(17.6868, 83.2185, 10);
}

function initDriverPanel() {
  const routeText = document.getElementById("driverRoute");
  if (!routeText || routeText.textContent.trim() === "null") return;
  const route = JSON.parse(routeText.textContent);
  const map = L.map("driverMap").setView([route.Stops[0].Latitude, route.Stops[0].Longitude], 13);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}", {
    attribution: '&copy; OpenStreetMap contributors',
    maxZoom: 19
  }).addTo(map);
  const coordinates = route.Stops.map(stop => [stop.Latitude, stop.Longitude]);
  const osrmCoordinates = route.Stops.map(stop => `${stop.Longitude},${stop.Latitude}`).join(";");
  fetch(`https://router.project-osrm.org/route/v1/driving/${osrmCoordinates}?overview=full&geometries=geojson`)
    .then(response => response.ok ? response.json() : null)
    .then(data => {
      if (data && data.routes && data.routes[0]) {
        L.polyline(data.routes[0].geometry.coordinates.map(pair => [pair[1], pair[0]]),
          {color: "#1769e0", weight: 5, opacity: 0.8}).addTo(map);
      }
    })
    .catch(() => {});
  route.Stops.forEach(stop => L.marker([stop.Latitude, stop.Longitude]).bindPopup(stop.Name).addTo(map));
  let deviceMarker = null;
  let watchId = null;
  let lastPost = 0;

  const status = document.getElementById("gpsStatus");
  const errorBox = document.getElementById("gpsError");
  const startButton = document.getElementById("startGps");
  const stopButton = document.getElementById("stopGps");

  async function sendPosition(position) {
    const now = Date.now();
    if (now - lastPost < 7000) return;
    lastPost = now;
    const coords = position.coords;
    document.getElementById("latitude").textContent = coords.latitude.toFixed(6);
    document.getElementById("longitude").textContent = coords.longitude.toFixed(6);
    document.getElementById("accuracy").textContent = `${Math.round(coords.accuracy)} m`;
    document.getElementById("lastUpdate").textContent = new Date(position.timestamp).toLocaleTimeString();

    const latLng = [coords.latitude, coords.longitude];
    if (deviceMarker) deviceMarker.setLatLng(latLng);
    else deviceMarker = L.marker(latLng).addTo(map);
    map.flyTo(latLng, 16);

    try {
      const response = await fetch("/api/v1/track", {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-CSRF-Token": document.querySelector('meta[name="csrf-token"]').content},
        body: JSON.stringify({
          bus_id: startButton.dataset.bus,
          latitude: coords.latitude,
          longitude: coords.longitude,
          accuracy: coords.accuracy,
          speed: coords.speed == null ? 0 : coords.speed * 3.6,
          heading: coords.heading == null ? 0 : coords.heading,
          timestamp: new Date(position.timestamp).toISOString()
        })
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Location update failed");
      status.className = "gps-status connected";
      status.innerHTML = "<span></span> GPS connected";
      errorBox.classList.add("d-none");
    } catch (error) {
      status.className = "gps-status error";
      status.innerHTML = "<span></span> Backend update failed";
      errorBox.textContent = error.message;
      errorBox.classList.remove("d-none");
    }
  }

  startButton.addEventListener("click", async () => {
    if (!navigator.geolocation) {
      errorBox.textContent = "Geolocation is not supported by this browser.";
      errorBox.classList.remove("d-none");
      return;
    }
    errorBox.classList.add("d-none");
    status.className = "gps-status connected";
    status.innerHTML = "<span></span> Starting GPS...";
    startButton.disabled = true;
    stopButton.disabled = false;
    try {
      const startResponse = await fetch("/api/v1/driver/start", {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-CSRF-Token": document.querySelector('meta[name="csrf-token"]').content},
        body: JSON.stringify({bus_id: startButton.dataset.bus})
      });
      const startResult = await startResponse.json();
      if (!startResponse.ok) throw new Error(startResult.error || "Unable to start tracking");
    } catch (error) {
      startButton.disabled = false;
      stopButton.disabled = true;
      status.className = "gps-status error";
      status.innerHTML = "<span></span> Session start failed";
      errorBox.textContent = error.message;
      errorBox.classList.remove("d-none");
      return;
    }
    watchId = navigator.geolocation.watchPosition(
      sendPosition,
      error => {
        status.className = "gps-status error";
        status.innerHTML = "<span></span> GPS connection error";
        errorBox.textContent = error.message;
        errorBox.classList.remove("d-none");
      },
      {enableHighAccuracy: true, maximumAge: 3000, timeout: 15000}
    );
  });

  stopButton.addEventListener("click", async () => {
    if (watchId !== null) navigator.geolocation.clearWatch(watchId);
    watchId = null;
    startButton.disabled = false;
    stopButton.disabled = true;
    status.className = "gps-status";
    status.innerHTML = "<span></span> GPS stopped";
    try {
      await fetch("/api/v1/driver/stop", {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-CSRF-Token": document.querySelector('meta[name="csrf-token"]').content},
        body: JSON.stringify({})
      });
    } catch (error) {
      console.warn(error);
    }
  });
}
