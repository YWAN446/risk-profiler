"""
overall_scoring/overall_scoring.py

Overall Risk Aggregation Module

Responsibilities
----------------
- List available domain result files
- Load JSON results
- Validate correct domain selection
- Build unified input structure
- Compute overall score
- Generate interpretation and recommendations
- Save final overall result
"""

from pathlib import Path
import json
from datetime import datetime


# =========================================================
# PATH
# =========================================================

RESULTS_DIR = Path(__file__).resolve().parents[1] / "survey_results"


# =========================================================
# FILE HANDLING
# =========================================================

def list_result_files():
    """
    Scan survey_results/ and group files by domain.
    """
    files = list(RESULTS_DIR.glob("*.json"))

    grouped = {
        "domain1": [],
        "domain2": [],
        "domain3": [],
    }

    for f in files:
        name = f.name.lower()

        if "domain1" in name:
            grouped["domain1"].append(str(f))
        elif "domain2" in name:
            grouped["domain2"].append(str(f))
        elif "domain3" in name:
            grouped["domain3"].append(str(f))

    for k in grouped:
        grouped[k].sort(reverse=True)

    return grouped


def load_result_json(path: str):
    """
    Load a JSON result file.
    """
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# =========================================================
# VALIDATION
# =========================================================

def validate_selected_files(d1_path, d2_path, d3_path):
    """
    Ensure selected files match expected domains.
    """
    errors = []

    if not d1_path or "domain1" not in d1_path.lower():
        errors.append("Selected Domain 1 file is invalid.")

    if not d2_path or "domain2" not in d2_path.lower():
        errors.append("Selected Domain 2 file is invalid.")

    if not d3_path or "domain3" not in d3_path.lower():
        errors.append("Selected Domain 3 file is invalid.")

    return errors


# =========================================================
# BUILD INPUT
# =========================================================

def build_overall_input(d1_json, d2_json, d3_json):
    """
    Extract key fields needed for scoring.
    """
    try:
        d1_summary = d1_json.get("summary", {})
        d2_summary = d2_json.get("summary", {})
        d3_summary = d3_json.get("summary", {})

        d1_score = d1_summary.get("weighted_score")
        d2_score = d2_summary.get("weighted_score")
        d3_multiplier = d3_summary.get("risk_multiplier")

        return {
            "domain1_score": d1_score,
            "domain2_score": d2_score,
            "domain3_multiplier": d3_multiplier,
            "domain1_summary": d1_summary,
            "domain2_summary": d2_summary,
            "domain3_summary": d3_summary,
            "domain1_raw": d1_json,
            "domain2_raw": d2_json,
            "domain3_raw": d3_json,
        }

    except Exception as e:
        raise ValueError(f"Error building input: {e}")


# =========================================================
# SCORING
# =========================================================

def compute_overall_score(data: dict):
    """
    Compute baseline and final score.
    """
    d1 = data.get("domain1_score")
    d2 = data.get("domain2_score")
    m = data.get("domain3_multiplier")

    if d1 is None:
        raise ValueError("Missing Domain 1 weighted_score in summary.")
    if d2 is None:
        raise ValueError("Missing Domain 2 weighted_score in summary.")
    if m is None:
        raise ValueError("Missing Domain 3 risk_multiplier in summary.")

    baseline = d1 + d2
    final = round(baseline * m, 2)

    return baseline, final


def get_risk_level(score: float):
    """
    Simple risk level classification.
    """
    if score < 1.0:
        return "Low"
    elif score < 2.0:
        return "Moderate"
    else:
        return "High"


# =========================================================
# HIGHLIGHTS / INTERPRETATION / RECOMMENDATIONS
# =========================================================

def build_domain_highlights(data: dict):
    """
    Build short human-readable highlights from each domain summary.
    """
    d1 = data.get("domain1_summary", {})
    d2 = data.get("domain2_summary", {})
    d3 = data.get("domain3_summary", {})

    d1_highlights = []
    d2_highlights = []
    d3_highlights = []

    # Domain 1
    if d1.get("high_risk_age_children", 0):
        d1_highlights.append(
            f"{d1.get('high_risk_age_children')} high-risk young child(ren) in the household"
        )
    if d1.get("malnourished_children", 0):
        d1_highlights.append(
            f"{d1.get('malnourished_children')} child(ren) with malnutrition concerns"
        )
    if d1.get("vulnerable_members_present") is True:
        d1_highlights.append("other vulnerable household members are present")
    if not d1_highlights:
        d1_highlights.append("no major additional vulnerability signal identified")

    # Domain 2
    treats_water = d2.get("treats_water")
    if treats_water is False:
        d2_highlights.append("drinking water is not consistently treated")

    wash_station = str(d2.get("handwashing_station", "")).lower()
    if "water only" in wash_station:
        d2_highlights.append("handwashing area appears to have water only")
    elif "none" in wash_station or "no designated" in wash_station:
        d2_highlights.append("no clearly designated handwashing place")

    wash_after = str(d2.get("washes_after_toilet", "")).lower()
    if wash_after in {"sometimes", "rarely", "never"}:
        d2_highlights.append("handwashing after toilet use is inconsistent")

    toilet_type = str(d2.get("toilet_type", "")).lower()
    if toilet_type and toilet_type not in {"flush toilet", "piped sewer"}:
        d2_highlights.append(f"toilet type recorded as {d2.get('toilet_type')}")

    if not d2_highlights:
        d2_highlights.append("no major WASH warning sign identified from this survey")

    # Domain 3
    if d3.get("recent_heatwave") is True:
        d3_highlights.append("recent heatwave / very hot weather reported")
    if d3.get("recent_heavy_rain") is True:
        d3_highlights.append("recent heavy rainfall reported")
    if d3.get("recent_flood") is True:
        d3_highlights.append("recent flooding reported")
    if d3.get("community_diarrhoea_outbreak") is True:
        d3_highlights.append("community diarrhoea signal reported")
    if d3.get("water_interruption") is True:
        d3_highlights.append("recent household water interruption reported")
    if d3.get("extended_water_storage") is True:
        d3_highlights.append("water stored longer than usual")
    if not d3_highlights:
        d3_highlights.append("no major short-term environmental trigger identified")

    return {
        "domain1": d1_highlights,
        "domain2": d2_highlights,
        "domain3": d3_highlights,
    }


def generate_interpretation(data: dict, baseline: float, final: float, risk_level: str):
    """
    Generate a short interpretation paragraph.
    """
    multiplier = data.get("domain3_multiplier")

    return (
        f"The baseline risk score from Domains 1 and 2 is {baseline:.2f}. "
        f"Domain 3 applies a short-term multiplier of {multiplier:.2f} to reflect recent temporal or environmental conditions. "
        f"The final adjusted risk score is {final:.2f}, which is classified as {risk_level} risk."
    )


def generate_recommendations(data: dict, baseline: float, final: float):
    """
    Generate short rule-based recommendations.
    """
    d1 = data.get("domain1_summary", {})
    d2 = data.get("domain2_summary", {})
    d3 = data.get("domain3_summary", {})

    recommendations = []

    # Domain 3 driven short-term recommendations
    if d3.get("recent_flood") is True or d3.get("recent_heavy_rain") is True:
        recommendations.append(
            "Use extra caution with drinking water after recent heavy rainfall or flooding."
        )

    if d3.get("extended_water_storage") is True:
        recommendations.append(
            "Store water as safely as possible and keep containers covered and clean."
        )

    if d3.get("community_diarrhoea_outbreak") is True:
        recommendations.append(
            "Monitor household members closely for diarrhoea symptoms and early dehydration."
        )

    if d3.get("recent_heatwave") is True:
        recommendations.append(
            "During very hot weather, pay extra attention to hydration and safe water access."
        )

    # Domain 2 driven recommendations
    if d2.get("treats_water") is False:
        recommendations.append(
            "Treat drinking water consistently before use."
        )

    wash_after = str(d2.get("washes_after_toilet", "")).lower()
    if wash_after in {"sometimes", "rarely", "never"}:
        recommendations.append(
            "Strengthen handwashing with soap after toilet use, especially for caregivers and children."
        )

    wash_station = str(d2.get("handwashing_station", "")).lower()
    if "water only" in wash_station or "none" in wash_station or "no designated" in wash_station:
        recommendations.append(
            "Keep a reliable handwashing place with soap and water available if possible."
        )

    # Domain 1 driven recommendations
    if d1.get("high_risk_age_children", 0):
        recommendations.append(
            "Pay special attention to young children because they may be more vulnerable to diarrhoeal illness."
        )

    if d1.get("malnourished_children", 0):
        recommendations.append(
            "Children with nutrition concerns may need closer monitoring during higher-risk periods."
        )

    # General fallback
    if not recommendations:
        recommendations.append(
            "Maintain safe drinking water, sanitation, and handwashing practices."
        )

    # Optional small general summary based on final risk
    if final >= 2.0:
        recommendations.append(
            "Because the overall risk is high, reinforce preventive practices immediately and monitor symptoms closely."
        )
    elif final >= 1.0:
        recommendations.append(
            "Because the overall risk is elevated, maintain careful preventive practices over the next several days."
        )

    # keep short and readable
    unique_recs = []
    for rec in recommendations:
        if rec not in unique_recs:
            unique_recs.append(rec)

    return unique_recs[:5]


# =========================================================
# MAIN PIPELINE
# =========================================================

def generate_overall_result(d1_path, d2_path, d3_path):
    """
    Main entry point for overall scoring.
    """
    errors = validate_selected_files(d1_path, d2_path, d3_path)
    if errors:
        return {"error": errors}

    d1 = load_result_json(d1_path)
    d2 = load_result_json(d2_path)
    d3 = load_result_json(d3_path)

    data = build_overall_input(d1, d2, d3)
    baseline, final = compute_overall_score(data)
    risk_level = get_risk_level(final)

    highlights = build_domain_highlights(data)
    interpretation = generate_interpretation(data, baseline, final, risk_level)
    recommendations = generate_recommendations(data, baseline, final)

    result = {
        "selected_files": {
            "domain1": d1_path,
            "domain2": d2_path,
            "domain3": d3_path,
        },
        "scores": {
            "domain1": data["domain1_score"],
            "domain2": data["domain2_score"],
            "baseline": round(baseline, 2),
            "multiplier": data["domain3_multiplier"],
            "final_score": final,
            "risk_level": risk_level,
        },
        "domain_highlights": highlights,
        "interpretation": interpretation,
        "recommendations": recommendations,
        "timestamp": datetime.now().isoformat(),
    }

    return result


# =========================================================
# SAVE RESULT
# =========================================================

def save_overall_result(result: dict):
    """
    Save overall result to survey_results/
    """
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = RESULTS_DIR / f"overall_result_{ts}.json"

    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    return str(path)