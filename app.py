import os
import requests
from flask import Flask, render_template, request
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
API_KEY = os.getenv("TANKERKOENIG_API_KEY")

def get_coordinates(location):
    """Wandelt Stadt oder PLZ über OpenStreetMap in (lat, lng) um."""
    url = "https://nominatim.openstreetmap.org/search"
    params = {
        "q": f"{location}, Deutschland",
        "format": "json",
        "limit": 1
    }
    headers = {"User-Agent": "YasinTankRechner/1.0"}
    resp = requests.get(url, params=params, headers=headers, timeout=5)
    data = resp.json()
    if data:
        return float(data[0]["lat"]), float(data[0]["lon"]), data[0]["display_name"].split(",")[0]
    return None, None, None

@app.route("/", methods=["GET", "POST"])
def index():
    stations = []
    error = None
    form_data = {
        "location": "Augsburg",
        "radius": 5,
        "fuel_type": "e10",
        "liters": 45.0,
        "consumption": 7.0,
        "e10_extra_pct": 1.5
    }

    if request.method == "POST":
        form_data["location"] = request.form.get("location", "Augsburg").strip()
        form_data["radius"] = int(request.form.get("radius", 5))
        form_data["fuel_type"] = request.form.get("fuel_type", "e10")
        form_data["liters"] = float(request.form.get("liters", 45))
        form_data["consumption"] = float(request.form.get("consumption", 7.0))
        form_data["e10_extra_pct"] = float(request.form.get("e10_extra_pct", 1.5))

        if not API_KEY:
            error = "Kein API-Key in der .env Datei gefunden!"
            return render_template("index.html", stations=stations, error=error, form=form_data)

        lat, lng, resolved_city = get_coordinates(form_data["location"])
        if lat is None:
            error = f"Ort '{form_data['location']}' konnte nicht gefunden werden."
            return render_template("index.html", stations=stations, error=error, form=form_data)

        # Tankerkönig Umkreissuche (type="all" liefert Diesel, E5 und E10 gleichzeitig)
        tk_url = "https://creativecommons.tankerkoenig.de/json/list.php"
        params = {
            "lat": lat,
            "lng": lng,
            "rad": form_data["radius"],
            "sort": "dist",
            "type": "all",
            "apikey": API_KEY
        }

        try:
            resp = requests.get(tk_url, params=params, timeout=5)
            data = resp.json()

            if not data.get("ok"):
                error = f"Tankerkönig API Fehler: {data.get('message', 'Unbekannter Fehler')}"
            else:
                for s in data.get("stations", []):
                    fuel_key = form_data["fuel_type"]
                    price = s.get(fuel_key)
                    if not price or not s.get("isOpen"):
                        continue

                    dist_one_way = float(s.get("dist", 0))
                    detour_km = dist_one_way * 2  # Hin- und Rückweg
                    detour_liters = (detour_km / 100.0) * form_data["consumption"]
                    detour_cost = detour_liters * price

                    fuel_cost = form_data["liters"] * price
                    total_cost = fuel_cost + detour_cost
                    effective_price_per_liter = total_cost / form_data["liters"]

                    # E5 vs. E10 Vergleich (nur relevant, wenn beide Preise da sind)
                    e5_price = s.get("e5")
                    e10_price = s.get("e10")
                    e10_tip = None
                    if e5_price and e10_price:
                        # Effektiver E10-Preis inkl. Mehrverbrauch
                        e10_real_equiv = e10_price * (1 + form_data["e10_extra_pct"] / 100.0)
                        diff_per_liter = e5_price - e10_real_equiv
                        if diff_per_liter > 0:
                            e10_tip = f"E10 lohnt sich (+{diff_per_liter * form_data['liters']:.2f} € Ersparnis trotz {form_data['e10_extra_pct']}% Mehrverbrauch)"
                        else:
                            e10_tip = f"E5 lohnt sich ({abs(diff_per_liter) * form_data['liters']:.2f} € günstiger als E10-Mehrverbrauch)"

                    stations.append({
                        "name": s.get("name"),
                        "brand": s.get("brand") or "Freie Tankstelle",
                        "street": f"{s.get('street', '')} {s.get('houseNumber', '')}".strip(),
                        "place": f"{s.get('postCode', '')} {s.get('place', '')}".strip(),
                        "dist": round(dist_one_way, 1),
                        "price": price,
                        "e5": e5_price,
                        "e10": e10_price,
                        "diesel": s.get("diesel"),
                        "detour_cost": round(detour_cost, 2),
                        "total_cost": round(total_cost, 2),
                        "effective_price": round(effective_price_per_liter, 3),
                        "e10_tip": e10_tip
                    })

                # Sortiere nach den echten Gesamtkosten inkl. Umweg!
                stations.sort(key=lambda x: x["total_cost"])

        except Exception as e:
            error = f"Verbindungsfehler zur API: {e}"

    return render_template("index.html", stations=stations, error=error, form=form_data)

if __name__ == "__main__":
    app.run(debug=True, port=5001)