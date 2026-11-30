import { useEffect, useMemo } from "react";
import { useNavigate } from "react-router-dom";
import { MapContainer, TileLayer, Marker, Popup } from "react-leaflet";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useDeals } from "../context/DealsContext";
import CenteredMessage from "../components/CenteredMessage";
import { dealStatus, endsIn, startsIn } from "../utils/deal";

const SINGAPORE = [1.3521, 103.8198];

function markerIcon(status) {
  return L.divIcon({
    className: "deal-marker",
    html: `<div style="width:14px;height:14px;border-radius:50%;border:2px solid #fff;background:${
      status === "expired" ? "var(--color-text-muted)" : "var(--color-primary)"
    };box-shadow:0 1px 3px rgba(0,0,0,.4);"></div>`,
    iconSize: [14, 14],
    iconAnchor: [7, 7],
  });
}

export default function MapPage() {
  const { deals, loading } = useDeals();
  const navigate = useNavigate();

  const markers = useMemo(
    () =>
      deals
        .filter((deal) => deal.lat != null && deal.lng != null)
        .map((deal) => ({ ...deal, status: dealStatus(deal), icon: markerIcon(dealStatus(deal)) })),
    [deals],
  );

  useEffect(() => {
    document.querySelectorAll(".leaflet-container").forEach((el) => {
      el.style.height = "100%";
      el.style.width = "100%";
    });
  }, [markers]);

  return (
    <div className="map-page w-full">
      {loading ? (
        <CenteredMessage text="Loading map..." />
      ) : (
        <MapContainer
          center={SINGAPORE}
          zoom={11}
          scrollWheelZoom={false}
          className="h-full w-full z-0"
        >
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />
          {markers.map((deal) => (
            <Marker
              key={deal.id}
              position={[deal.lat, deal.lng]}
              icon={deal.icon}
              eventHandlers={{ click: () => navigate(`/deal/${deal.id}`) }}
            >
              <Popup>
                <div className="min-w-[180px]">
                  <div className="text-sm font-semibold">{deal.title}</div>
                  <div className="text-xs text-content-secondary">{deal.venue_name}</div>
                  <div className="text-[11px] mt-1" style={{ color: "var(--color-text-muted)" }}>
                    {deal.status === "active"
                      ? endsIn(deal) ?? "ongoing"
                      : deal.status === "upcoming"
                        ? startsIn(deal)
                        : "expired"}
                  </div>
                </div>
              </Popup>
            </Marker>
          ))}
        </MapContainer>
      )}
    </div>
  );
}