Extract Domain 3 (Temporal / Seasonal Factors) structured data from the full conversation.

Return ONLY JSON with exactly these keys:
{
  "recent_heatwave": boolean | null,
  "recent_heavy_rain": boolean | null,
  "recent_flood": boolean | null,
  "most_recent_event_date": string | null,
  "event_recency_days": integer | null,
  "community_diarrhoea_outbreak": boolean | null,
  "water_interruption": boolean | null,
  "extended_water_storage": boolean | null
}

Rules:

GENERAL:
- Use null if not provided, unclear, or not confirmed.
- Do NOT guess or infer beyond the user's answer.
- Prefer explicit statements over assumptions.

Q1 (events):
- If respondent explicitly says "none":
  set recent_heatwave=false, recent_heavy_rain=false, recent_flood=false.

- If respondent mentions any of the following, map accordingly:

  Heatwave:
  - "heatwave", "very hot", "extreme heat", "hot weather"
  → recent_heatwave = true

  Heavy rain:
  - "heavy rain", "rainfall", "downpour", "strong rain", "monsoon"
  → recent_heavy_rain = true

  Flood:
  - "flood", "flooding", "floodwater", "water entered houses"
  → recent_flood = true

- If multiple events are mentioned, set all corresponding fields to true.

- If the answer is vague (e.g., "yes", "bad weather", "storm") AND no clear follow-up clarification is present:
  → keep all event fields as null.

Q2 (timing):
- If user provides ISO date (YYYY-MM-DD):
  → most_recent_event_date = that date

- If user provides recency:
  Accept:
  - "5"
  - "5 days"
  - "5 days ago"
  → event_recency_days = 5

- If vague (e.g., "recently", "last week", "a few days ago"):
  → event_recency_days = null

- Do NOT convert recency into date unless explicitly provided.

Q3:
- Map clear yes/no:
  → community_diarrhoea_outbreak = true/false

Q4:
- Map clear yes/no:
  → water_interruption = true/false

Q4a:
- Map clear yes/no:
  → extended_water_storage = true/false

Consistency:
- If Q1 is "none", then:
  - event_recency_days should be null unless explicitly provided as "none"
  - most_recent_event_date should be null

Return JSON only. No markdown. No extra text.