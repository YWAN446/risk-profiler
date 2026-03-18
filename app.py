"""
Risk Profiler Survey Bot - Gradio Web Interface
Multi-domain: Domain 1 + Domain 2 + Domain 3 + Overall Scoring
"""
import json
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv
import gradio as gr

from agents.domain1_agent import (
    get_conversation_agent as get_domain1_conversation_agent,
    get_extraction_agent as get_domain1_extraction_agent,
    Domain1SurveyDeps,
)
from models.domain1 import Domain1Data

from agents.domain2_agent import (
    get_domain2_conversation_agent,
    get_domain2_validation_agent,
    get_domain2_extraction_agent,
)
from models.domain2 import Domain2SurveyDeps, Domain2Data

from agents.domain3_agent import (
    get_domain3_conversation_agent,
    get_domain3_validation_agent,
    get_domain3_next_step_agent,
    get_domain3_extraction_agent,
)
from models.domain3 import Domain3SurveyDeps, Domain3Data

from overall_scoring.overall_scoring import (
    list_result_files,
    generate_overall_result,
    save_overall_result,
)

from util import coerce_model_output_to_dict

load_dotenv()

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


def _read_text(path: Path, default: str = "") -> str:
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return default


# -----------------------------
# Domain 2 scripted questions
# -----------------------------
DOMAIN2_QUESTIONS = {
    "Q1": "Could you please tell me your main source of drinking water?",
    "Q2": "Do you treat your drinking water in any way to make it safer?",
    "Q2a": "What method do you use to treat your drinking water?",
    "Q3": "What type of toilet facility do you use?",
    "Q4": "Do you have a designated place for handwashing?",
    "Q5": "How often do you wash your hands after using the toilet?",
}

# -----------------------------
# Domain 3 scripted questions
# -----------------------------
DOMAIN3_QUESTIONS = {
    "Q1": 'In the past 14 days, which of the following has your community experienced: heatwave/very hot weather, heavy rainfall, flooding, or none? You can say one, more than one, or "none".',
    "Q2": 'About when did the MOST RECENT event happen? Please give a date (YYYY-MM-DD) or how many days ago (0–14). If none, say "none".',
    "Q2a": "If you're not sure of the exact date, about how many days ago was it (0–14)?",
    "Q3": "In the past 14 days, have you heard of many people in your community having diarrhoea? Please answer Yes or No.",
    "Q4": "In the past 14 days, has your household had any water supply interruptions? Please answer Yes or No.",
    "Q4a": "Did the interruption cause you to store water longer than usual? Please answer Yes or No.",
}


_YES = {"yes", "y", "yeah", "yup", "yep", "true", "1"}
_NO = {"no", "n", "nope", "false", "0"}


def _norm(s) -> str:
    return str(s or "").strip().lower()


def _infer_yesno(user_answer: str):
    s = _norm(user_answer)
    if not s:
        return None
    tokens = [t for t in s.replace(",", " ").replace(".", " ").split() if t]
    if not tokens:
        return None
    if tokens[0] in _YES:
        return True
    if tokens[0] in _NO:
        return False
    if any(t in _YES for t in tokens):
        return True
    if any(t in _NO for t in tokens):
        return False
    return None


def _infer_treats_water(user_answer: str):
    s = _norm(user_answer)
    if any(
        k in s
        for k in [
            "boil",
            "boiled",
            "boiling",
            "filter",
            "filtered",
            "filtration",
            "chlorine",
            "bleach",
            "tablet",
            "tabs",
        ]
    ):
        return True

    tokens = [t for t in s.replace(",", " ").replace(".", " ").split() if t]
    if not tokens:
        return None

    if tokens[0] in _YES:
        return True
    if tokens[0] in _NO:
        return False

    if any(t in _YES for t in tokens):
        return True
    if any(t in _NO for t in tokens):
        return False

    return None


def _infer_treatment_method(user_answer: str):
    s = _norm(user_answer)
    if any(k in s for k in ["boil", "boiled", "boiling"]):
        return "boil"
    if any(k in s for k in ["filter", "filtered", "filtration"]):
        return "filter"
    if any(k in s for k in ["chlorine", "bleach", "tablet", "tabs"]):
        return "chlorine"
    return None


Q4_FOLLOWUP = "Is it usually soap and water, water only, or no designated place?"


def _q4_needs_followup(user_answer: str) -> bool:
    s = _norm(user_answer)
    if not s:
        return True

    neg_markers = ["no", "none", "don't have", "do not have", "without", "no designated"]
    place_markers = ["place", "station", "sink", "tap", "handwash", "hand wash", "washing hands"]
    if any(n in s for n in neg_markers) and any(p in s for p in place_markers):
        return False

    if "soap" in s and any(w in s for w in ["water", "sink", "tap", "tippy", "station", "place"]):
        return False

    if any(k in s for k in ["water only", "no soap", "without soap"]):
        return False

    if "water" in s and "soap" not in s:
        return False

    if any(k in s for k in ["sink", "tap"]) and "soap" not in s and "water" not in s:
        return True

    if s in {"yes", "y", "yeah", "yup", "sure", "we do", "we have", "sometimes", "maybe"}:
        return True

    return True


def _infer_event_timing(user_answer: str):
    s = _norm(user_answer)
    if not s:
        return None

    if s in {"none", "no", "n/a", "na"}:
        return {"most_recent_event_date": None, "event_recency_days": None}

    try:
        dt = s.split()[0]
        datetime.strptime(dt, "%Y-%m-%d")
        return {"most_recent_event_date": dt, "event_recency_days": None}
    except Exception:
        pass

    import re
    m = re.search(r"\b(\d{1,2})\b", s)
    if m:
        d = int(m.group(1))
        if 0 <= d <= 14:
            return {"most_recent_event_date": None, "event_recency_days": d}

    return None


class SurveySession:
    def __init__(self, domain_id: str):
        self.domain_id = domain_id
        self.is_complete = False
        self.result_data = None

        if domain_id == "domain1":
            self.conversation_agent = get_domain1_conversation_agent()
            self.extraction_agent = get_domain1_extraction_agent()
            self.deps = Domain1SurveyDeps()
            self.data_cls = Domain1Data
            self.domain_name = "Domain 1 - Demographics & Vulnerability Factors"
            self.next_step_template = _read_text(PROMPTS_DIR / "domain1_next_step.md")
            self.completion_template = _read_text(PROMPTS_DIR / "domain1_completion.md")
            self.output_prefix = "domain1_survey"

        elif domain_id == "domain2":
            self.conversation_agent = get_domain2_conversation_agent()
            self.validation_agent = get_domain2_validation_agent()
            self.extraction_agent = get_domain2_extraction_agent()

            self.deps = Domain2SurveyDeps()
            self.data_cls = Domain2Data
            self.domain_name = "Domain 2 - WASH (Water, Sanitation, Handwashing)"
            self.completion_template = _read_text(PROMPTS_DIR / "domain2_completion.md")
            self.output_prefix = "domain2_survey"

            self.d2_qid = "Q1"
            self.d2_followup_asked = False

            self.d2_validated = {
                "water_source": None,
                "treats_water": None,
                "water_treatment_method": None,
                "toilet_type": None,
                "handwashing_station": None,
                "washes_after_toilet": None,
            }

        elif domain_id == "domain3":
            self.conversation_agent = get_domain3_conversation_agent()
            self.validation_agent = get_domain3_validation_agent()
            self.next_step_agent = get_domain3_next_step_agent()
            self.extraction_agent = get_domain3_extraction_agent()

            self.deps = Domain3SurveyDeps()
            self.data_cls = Domain3Data
            self.domain_name = "Domain 3 - Temporal / Seasonal Factors"
            self.completion_template = _read_text(PROMPTS_DIR / "domain3_completion.md")
            self.output_prefix = "domain3_survey"

            self.d3_qid = "Q1"
            self.d3_followup_asked = False

            self.d3_validated = {
                "recent_heatwave": None,
                "recent_heavy_rain": None,
                "recent_flood": None,
                "most_recent_event_date": None,
                "event_recency_days": None,
                "community_diarrhoea_outbreak": None,
                "water_interruption": None,
                "extended_water_storage": None,
            }

        else:
            raise ValueError(f"Unknown domain_id: {domain_id}")

    async def get_initial_greeting(self) -> str:
        if self.domain_id == "domain2":
            msg = "Hello! Thank you for participating in our survey. " + DOMAIN2_QUESTIONS["Q1"]
            self.deps.conversation_history.append(f"Agent: {msg}")
            return msg

        if self.domain_id == "domain3":
            msg = "Hello! Thank you for participating in our survey. " + DOMAIN3_QUESTIONS["Q1"]
            self.deps.conversation_history.append(f"Agent: {msg}")
            return msg

        result = await self.conversation_agent.run(
            "Start the survey by greeting the respondent and then ask Q1.",
            deps=self.deps,
        )
        agent_response = result.response.text
        self.deps.conversation_history.append(f"Agent: {agent_response}")
        return agent_response

    async def process_response(self, user_input: str) -> str:
        if self.is_complete:
            return "The survey is already complete. Please click 'New Survey' to start again."

        self.deps.conversation_history.append(f"Respondent: {user_input}")

        if self.domain_id == "domain2":
            next_msg = await self._domain2_next(user_input)
            self.deps.conversation_history.append(f"Agent: {next_msg}")

            if next_msg == "SURVEY_COMPLETE":
                self.is_complete = True
                await self._extract_data()
                return self._format_completion_message()

            return next_msg

        if self.domain_id == "domain3":
            next_msg = await self._domain3_next(user_input)
            self.deps.conversation_history.append(f"Agent: {next_msg}")

            if next_msg == "SURVEY_COMPLETE":
                self.is_complete = True
                await self._extract_data()
                return self._format_completion_message()

            return next_msg

        transcript = "\n".join(self.deps.conversation_history)
        next_step_prompt = self.next_step_template.format(
            transcript=transcript,
            user_input=user_input,
        )

        result = await self.conversation_agent.run(next_step_prompt, deps=self.deps)
        agent_response = result.response.text
        self.deps.conversation_history.append(f"Agent: {agent_response}")

        if "SURVEY_COMPLETE" in agent_response:
            self.is_complete = True
            await self._extract_data()
            return self._format_completion_message()

        return agent_response

    async def _domain2_next(self, user_input: str) -> str:
        qid = self.d2_qid

        if qid == "Q2":
            tw = _infer_treats_water(user_input)

            if tw is None:
                if not self.d2_followup_asked:
                    self.d2_followup_asked = True
                    return "Please answer Yes or No. Do you treat your drinking water?"
                self.d2_validated["treats_water"] = None
                self.d2_followup_asked = False
                self.d2_qid = "Q3"
                return DOMAIN2_QUESTIONS["Q3"]

            self.d2_validated["treats_water"] = tw
            self.d2_followup_asked = False

            if tw is False:
                self.d2_qid = "Q3"
                return DOMAIN2_QUESTIONS["Q3"]

            method = _infer_treatment_method(user_input)
            if method is not None:
                self.d2_validated["water_treatment_method"] = method
                self.d2_qid = "Q3"
                return DOMAIN2_QUESTIONS["Q3"]

            self.d2_qid = "Q2a"
            return DOMAIN2_QUESTIONS["Q2a"]

        if qid == "Q4":
            if _q4_needs_followup(user_input):
                if not self.d2_followup_asked:
                    self.d2_followup_asked = True
                    return Q4_FOLLOWUP

                self._domain2_record("Q4", None)
                self.d2_followup_asked = False
                self._domain2_advance()
                return self._domain2_next_question_or_complete()

        qtext = DOMAIN2_QUESTIONS[qid]
        v = await self.validation_agent.run(
            {
                "question_id": qid,
                "question_text": qtext,
                "user_answer": user_input,
            }
        )

        decision = v.output if hasattr(v, "output") and v.output is not None else v.response
        status_raw = decision.get("status")
        status = (status_raw or "").strip().upper()
        followup = decision.get("followup")

        if status not in {"OK", "NEED_FOLLOWUP", "GIVE_UP"}:
            status = "GIVE_UP"

        if status == "NEED_FOLLOWUP":
            if (not self.d2_followup_asked) and followup:
                self.d2_followup_asked = True
                return followup
            status = "GIVE_UP"

        if status == "GIVE_UP":
            self._domain2_record(qid, None)
            self.d2_followup_asked = False
            self._domain2_advance()
            return self._domain2_next_question_or_complete()

        self._domain2_record(qid, user_input)
        self.d2_followup_asked = False
        self._domain2_advance()
        return self._domain2_next_question_or_complete()

    def _domain2_record(self, qid: str, value):
        if qid == "Q1":
            self.d2_validated["water_source"] = value
        elif qid == "Q2":
            pass
        elif qid == "Q2a":
            self.d2_validated["water_treatment_method"] = value
        elif qid == "Q3":
            self.d2_validated["toilet_type"] = value
        elif qid == "Q4":
            self.d2_validated["handwashing_station"] = value
        elif qid == "Q5":
            self.d2_validated["washes_after_toilet"] = value

    def _domain2_advance(self):
        order = ["Q1", "Q2", "Q2a", "Q3", "Q4", "Q5"]
        try:
            idx = order.index(self.d2_qid)
        except ValueError:
            self.d2_qid = "Q5"
            return

        if idx >= len(order) - 1:
            self.d2_qid = "DONE"
            return

        nxt = order[idx + 1]

        if nxt == "Q2a":
            if self.d2_validated.get("treats_water") is not True:
                nxt = "Q3"
            elif self.d2_validated.get("water_treatment_method") is not None:
                nxt = "Q3"

        self.d2_qid = nxt

    def _domain2_next_question_or_complete(self) -> str:
        if self.d2_qid == "DONE":
            return "SURVEY_COMPLETE"
        return DOMAIN2_QUESTIONS[self.d2_qid]

    async def _domain3_next(self, user_input: str) -> str:
        qid = self.d3_qid

        if qid == "Q1":
            s = _norm(user_input)

            if s in {"none", "no", "nothing", "nothing happened"}:
                self.d3_validated["recent_heatwave"] = False
                self.d3_validated["recent_heavy_rain"] = False
                self.d3_validated["recent_flood"] = False
                self.d3_validated["most_recent_event_date"] = None
                self.d3_validated["event_recency_days"] = None
                self.d3_followup_asked = False
                self.d3_qid = "Q3"
                return DOMAIN3_QUESTIONS["Q3"]

            heat = any(k in s for k in ["heatwave", "very hot", "extreme heat", "hot weather", "heat"])
            rain = any(k in s for k in ["heavy rain", "rainfall", "downpour", "strong rain", "monsoon"])
            flood = any(k in s for k in ["flood", "flooding", "floodwater", "flood water", "water entered houses"])

            if heat:
                self.d3_validated["recent_heatwave"] = True
            if rain:
                self.d3_validated["recent_heavy_rain"] = True
            if flood:
                self.d3_validated["recent_flood"] = True

            if heat or rain or flood:
                self.d3_followup_asked = False
                self.d3_qid = "Q2"
                return DOMAIN3_QUESTIONS["Q2"]

            if not self.d3_followup_asked:
                self.d3_followup_asked = True
                return "Which event(s) happened: heatwave/very hot weather, heavy rainfall, flooding, or none?"

            self.d3_validated["recent_heatwave"] = None
            self.d3_validated["recent_heavy_rain"] = None
            self.d3_validated["recent_flood"] = None
            self.d3_validated["most_recent_event_date"] = None
            self.d3_validated["event_recency_days"] = None
            self.d3_followup_asked = False
            self.d3_qid = "Q3"
            return DOMAIN3_QUESTIONS["Q3"]

        if qid == "Q2":
            timing = _infer_event_timing(user_input)
            if timing is None:
                if not self.d3_followup_asked:
                    self.d3_followup_asked = True
                    self.d3_qid = "Q2a"
                    return DOMAIN3_QUESTIONS["Q2a"]

                self.d3_validated["most_recent_event_date"] = None
                self.d3_validated["event_recency_days"] = None
                self.d3_followup_asked = False
                self.d3_qid = "Q3"
                return DOMAIN3_QUESTIONS["Q3"]

            self.d3_validated["most_recent_event_date"] = timing.get("most_recent_event_date")
            self.d3_validated["event_recency_days"] = timing.get("event_recency_days")
            self.d3_followup_asked = False
            self.d3_qid = "Q3"
            return DOMAIN3_QUESTIONS["Q3"]

        if qid == "Q2a":
            timing = _infer_event_timing(user_input)
            days = None
            if timing is not None:
                days = timing.get("event_recency_days")

            if days is None:
                if not self.d3_followup_asked:
                    self.d3_followup_asked = True
                    return "About how many days ago (0–14)?"

                self.d3_validated["event_recency_days"] = None
                self.d3_validated["most_recent_event_date"] = None
                self.d3_followup_asked = False
                self.d3_qid = "Q3"
                return DOMAIN3_QUESTIONS["Q3"]

            self.d3_validated["event_recency_days"] = days
            self.d3_validated["most_recent_event_date"] = None
            self.d3_followup_asked = False
            self.d3_qid = "Q3"
            return DOMAIN3_QUESTIONS["Q3"]

        if qid == "Q4":
            yn = _infer_yesno(user_input)
            if yn is None:
                if not self.d3_followup_asked:
                    self.d3_followup_asked = True
                    return "Please answer Yes or No."
                self.d3_validated["water_interruption"] = None
                self.d3_followup_asked = False
                self.d3_qid = "DONE"
                return "SURVEY_COMPLETE"

            self.d3_validated["water_interruption"] = yn
            self.d3_followup_asked = False

            if yn is True:
                self.d3_qid = "Q4a"
                return DOMAIN3_QUESTIONS["Q4a"]

            self.d3_validated["extended_water_storage"] = False
            self.d3_qid = "DONE"
            return "SURVEY_COMPLETE"

        if qid == "Q4a":
            yn = _infer_yesno(user_input)
            if yn is None:
                if not self.d3_followup_asked:
                    self.d3_followup_asked = True
                    return "Please answer Yes or No."
                self.d3_validated["extended_water_storage"] = None
                self.d3_followup_asked = False
                self.d3_qid = "DONE"
                return "SURVEY_COMPLETE"

            self.d3_validated["extended_water_storage"] = yn
            self.d3_followup_asked = False
            self.d3_qid = "DONE"
            return "SURVEY_COMPLETE"

        qtext = DOMAIN3_QUESTIONS[qid]
        v = await self.validation_agent.run(
            {
                "question_id": qid,
                "question_text": qtext,
                "user_answer": user_input,
            }
        )

        decision = v.output if hasattr(v, "output") and v.output is not None else v.response
        status_raw = decision.get("status")
        status = (status_raw or "").strip().upper()
        followup = decision.get("followup")

        if status not in {"OK", "NEED_FOLLOWUP", "GIVE_UP"}:
            status = "GIVE_UP"

        if status == "NEED_FOLLOWUP":
            if (not self.d3_followup_asked) and followup:
                self.d3_followup_asked = True
                return followup
            status = "GIVE_UP"

        if status == "GIVE_UP":
            self._domain3_record(qid, None)
            self.d3_followup_asked = False
            self._domain3_advance()
            return self._domain3_next_question_or_complete()

        self._domain3_record(qid, user_input)
        self.d3_followup_asked = False
        self._domain3_advance()
        return self._domain3_next_question_or_complete()

    def _domain3_record(self, qid: str, value):
        if qid == "Q3":
            self.d3_validated["community_diarrhoea_outbreak"] = (
                _infer_yesno(value) if value is not None else None
            )

    def _domain3_advance(self):
        order = ["Q1", "Q2", "Q2a", "Q3", "Q4", "Q4a"]
        try:
            idx = order.index(self.d3_qid)
        except ValueError:
            self.d3_qid = "DONE"
            return

        if idx >= len(order) - 1:
            self.d3_qid = "DONE"
            return

        self.d3_qid = order[idx + 1]

    def _domain3_next_question_or_complete(self) -> str:
        if self.d3_qid == "DONE":
            return "SURVEY_COMPLETE"
        return DOMAIN3_QUESTIONS[self.d3_qid]

    async def _extract_data(self):
        conversation_text = "\n".join(self.deps.conversation_history)

        result = await self.extraction_agent.run(
            f"Extract the {self.domain_name} data from this conversation:\n\n{conversation_text}"
        )

        raw = result.output if hasattr(result, "output") and result.output is not None else result.response
        answers = coerce_model_output_to_dict(raw) or {}

        if self.domain_id == "domain2":
            for k, v in self.d2_validated.items():
                if v is not None:
                    answers[k] = v
            if self.d2_validated.get("treats_water") is not None:
                answers["treats_water"] = self.d2_validated["treats_water"]

        if self.domain_id == "domain3":
            for k, v in self.d3_validated.items():
                if v is not None:
                    answers[k] = v
            if self.d3_validated.get("water_interruption") is not None:
                answers["water_interruption"] = self.d3_validated["water_interruption"]
            if self.d3_validated.get("extended_water_storage") is not None:
                answers["extended_water_storage"] = self.d3_validated["extended_water_storage"]
            if self.d3_validated.get("community_diarrhoea_outbreak") is not None:
                answers["community_diarrhoea_outbreak"] = self.d3_validated["community_diarrhoea_outbreak"]

        if self.domain_id == "domain1":
            self.result_data = self.data_cls.from_answers(answers, strict_len=False)
        else:
            self.result_data = self.data_cls.from_answers(answers)

        self._save_results()

    def _save_results(self):
        if not self.result_data:
            return

        output_dir = Path("survey_results")
        output_dir.mkdir(exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_file = output_dir / f"{self.output_prefix}_{timestamp}.json"

        summary = self.result_data.get_risk_summary()
        output_data = {
            "timestamp": datetime.now().isoformat(),
            "domain": self.domain_name,
            "data": self.result_data.model_dump(mode="json"),
            "summary": summary,
        }

        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(output_data, f, indent=2, ensure_ascii=False)

    def _format_completion_message(self) -> str:
        if not self.result_data:
            return "Survey complete, but there was an error extracting data."

        summary = self.result_data.get_risk_summary()

        if self.domain_id == "domain2":
            return self.completion_template.format(
                water_source=summary.get("water_source", "Unknown"),
                treats_water=summary.get("treats_water", None),
                water_treatment_method=summary.get("water_treatment_method", "Unknown"),
                toilet_type=summary.get("toilet_type", "Unknown"),
                handwashing_station=summary.get("handwashing_station", "Unknown"),
                washes_after_toilet=summary.get("washes_after_toilet", "Unknown"),
                score=float(summary.get("wash_risk_score", 0.0)),
                weight=float(summary.get("domain_weight", 0.0)),
                weighted=float(summary.get("weighted_score", 0.0)),
            )

        if self.domain_id == "domain3":
            def _v(x):
                if x is True:
                    return "Yes"
                if x is False:
                    return "No"
                if x is None:
                    return "NA"
                return str(x)

            mapping = {
                "recent_heatwave": _v(summary.get("recent_heatwave")),
                "recent_heavy_rain": _v(summary.get("recent_heavy_rain")),
                "recent_flood": _v(summary.get("recent_flood")),
                "most_recent_event_date": _v(summary.get("most_recent_event_date")),
                "event_recency_days": _v(summary.get("event_recency_days")),
                "community_diarrhoea_outbreak": _v(summary.get("community_diarrhoea_outbreak")),
                "water_interruption": _v(summary.get("water_interruption")),
                "extended_water_storage": _v(summary.get("extended_water_storage")),
                "risk_multiplier": _v(summary.get("risk_multiplier")),
            }

            text = self.completion_template
            for k, val in mapping.items():
                text = text.replace(f"{{{{{k}}}}}", str(val))
                text = text.replace(f"{{{k}}}", str(val))

            return text

        return self.completion_template.format(
            total_children=summary.get("total_children", "Unknown"),
            high_risk_age_children=summary.get("high_risk_age_children", "Unknown"),
            malnourished_children=summary.get("malnourished_children", "Unknown"),
            vulnerable_members_present=(
                "Yes" if summary.get("vulnerable_members_present") is True
                else "No" if summary.get("vulnerable_members_present") is False
                else "Unknown"
            ),
            primary_caregiver_type=summary.get("primary_caregiver_type", "Unknown"),
            overall_vulnerability_score=f"{float(summary.get('overall_vulnerability_score', 0.0)):.2f}",
            domain_weight=f"{float(summary.get('domain_weight', 0.0)):.2f}",
            weighted_score=f"{float(summary.get('weighted_score', 0.0)):.2f}",
        )


sessions = {}


def _key(session_id: str, domain_id: str):
    return (session_id, domain_id)


def get_or_create_session(session_id: str, domain_id: str) -> SurveySession:
    k = _key(session_id, domain_id)
    if k not in sessions:
        sessions[k] = SurveySession(domain_id=domain_id)
    return sessions[k]


async def start_survey(session_id: str, domain_id: str):
    k = _key(session_id, domain_id)
    sessions[k] = SurveySession(domain_id=domain_id)
    greeting = await sessions[k].get_initial_greeting()
    return [{"role": "assistant", "content": greeting}]


async def chat(message: str, history: list, session_id: str, domain_id: str):
    if not message.strip():
        return history

    session = get_or_create_session(session_id, domain_id)

    if not history:
        greeting = await session.get_initial_greeting()
        history = [{"role": "assistant", "content": greeting}]

    response = await session.process_response(message)

    history.append({"role": "user", "content": message})
    history.append({"role": "assistant", "content": response})

    return history


def _basename(path_str: str | None) -> str:
    if not path_str:
        return "NA"
    return Path(path_str).name


def _format_overall_result(result: dict, saved_path: str | None = None) -> str:
    if "error" in result:
        errors = result["error"]
        if isinstance(errors, list):
            error_html = "".join(f"<li>{e}</li>" for e in errors)
        else:
            error_html = f"<li>{errors}</li>"

        return f"""
        <div style="padding:18px; border:1px solid #f3c2c2; border-radius:16px; background:#fff7f7;">
            <h2 style="margin-top:0; color:#b42318;">Overall Scoring Error</h2>
            <ul style="margin-bottom:0;">{error_html}</ul>
        </div>
        """

    scores = result.get("scores", {})
    selected = result.get("selected_files", {})
    interpretation = result.get("interpretation", "")
    recommendations = result.get("recommendations", [])
    highlights = result.get("domain_highlights", {})

    d1 = scores.get("domain1", "NA")
    d2 = scores.get("domain2", "NA")
    baseline = scores.get("baseline", "NA")
    mult = scores.get("multiplier", "NA")
    final = scores.get("final_score", "NA")
    risk_level = scores.get("risk_level", "NA")

    d1_highlights = highlights.get("domain1", [])
    d2_highlights = highlights.get("domain2", [])
    d3_highlights = highlights.get("domain3", [])

    def _bullets(items):
        if not items:
            return "<li>NA</li>"
        return "".join(f"<li>{x}</li>" for x in items)

    if risk_level == "Low":
        level_color = "#067647"
        level_bg = "#ecfdf3"
    elif risk_level == "Moderate":
        level_color = "#b54708"
        level_bg = "#fffaeb"
    else:
        level_color = "#b42318"
        level_bg = "#fef3f2"

    saved_html = f"""
    <div style="margin-top:20px;">
        <h3 style="margin-bottom:8px;">Saved Output</h3>
        <div style="padding:10px 12px; border:1px solid #e5e7eb; border-radius:10px; background:#f9fafb; font-family:monospace; font-size:13px;">
            {Path(saved_path).name}
        </div>
    </div>
    """ if saved_path else ""

    return f"""
    <div style="
        background:white;
        border:1px solid #e5e7eb;
        border-radius:18px;
        padding:24px;
        box-shadow:0 1px 3px rgba(0,0,0,0.06);
        line-height:1.55;
    ">
        <h2 style="margin-top:0; margin-bottom:18px;">Overall Risk Result</h2>

        <div style="display:flex; gap:16px; flex-wrap:wrap; margin-bottom:24px;">
            <div style="
                flex:1;
                min-width:220px;
                padding:18px;
                border-radius:16px;
                border:1px solid #e5e7eb;
                background:#f8fafc;
            ">
                <div style="font-size:13px; color:#667085; margin-bottom:6px;">Final Adjusted Score</div>
                <div style="font-size:32px; font-weight:700; color:#101828;">{final}</div>
            </div>

            <div style="
                flex:1;
                min-width:220px;
                padding:18px;
                border-radius:16px;
                border:1px solid #e5e7eb;
                background:{level_bg};
            ">
                <div style="font-size:13px; color:#667085; margin-bottom:6px;">Risk Level</div>
                <div style="font-size:30px; font-weight:700; color:{level_color};">{risk_level}</div>
            </div>
        </div>

        <div style="margin-bottom:20px;">
            <h3 style="margin-bottom:8px;">Selected Files</h3>
            <ul>
                <li><b>Domain 1:</b> {_basename(selected.get("domain1"))}</li>
                <li><b>Domain 2:</b> {_basename(selected.get("domain2"))}</li>
                <li><b>Domain 3:</b> {_basename(selected.get("domain3"))}</li>
            </ul>
        </div>

        <div style="margin-bottom:20px;">
            <h3 style="margin-bottom:8px;">Score Summary</h3>
            <ul>
                <li><b>Domain 1 weighted score:</b> {d1}</li>
                <li><b>Domain 2 weighted score:</b> {d2}</li>
                <li><b>Baseline score:</b> {baseline}</li>
                <li><b>Domain 3 multiplier:</b> {mult}</li>
                <li><b>Final adjusted score:</b> {final}</li>
                <li><b>Risk level:</b> {risk_level}</li>
            </ul>
        </div>

        <div style="margin-bottom:20px;">
            <h3 style="margin-bottom:8px;">Formula</h3>
            <ul>
                <li><b>Baseline = {d1} + {d2} = {baseline}</b></li>
                <li><b>Final adjusted score = {baseline} × {mult} = {final}</b></li>
            </ul>
        </div>

        <div style="margin-bottom:20px;">
            <h3 style="margin-bottom:8px;">Interpretation</h3>
            <p style="margin-top:0;">{interpretation}</p>
        </div>

        <div style="margin-bottom:20px;">
            <h3 style="margin-bottom:8px;">Domain Highlights</h3>

            <p style="margin-bottom:6px;"><b>Domain 1 - Demographics &amp; Vulnerability</b></p>
            <ul>{_bullets(d1_highlights)}</ul>

            <p style="margin-bottom:6px;"><b>Domain 2 - WASH</b></p>
            <ul>{_bullets(d2_highlights)}</ul>

            <p style="margin-bottom:6px;"><b>Domain 3 - Temporal / Seasonal</b></p>
            <ul>{_bullets(d3_highlights)}</ul>
        </div>

        <div>
            <h3 style="margin-bottom:8px;">Short Recommendations</h3>
            <ul>{_bullets(recommendations)}</ul>
        </div>

        {saved_html}
    </div>
    """


def _get_overall_choices():
    files = list_result_files()

    d1 = [(Path(f).name, f) for f in files.get("domain1", [])]
    d2 = [(Path(f).name, f) for f in files.get("domain2", [])]
    d3 = [(Path(f).name, f) for f in files.get("domain3", [])]

    return d1, d2, d3


def create_app():
    ui_intro = _read_text(PROMPTS_DIR / "ui_intro.md")
    ui_instructions = _read_text(PROMPTS_DIR / "ui_instructions.md")

    initial_d1_choices, initial_d2_choices, initial_d3_choices = _get_overall_choices()

    with gr.Blocks(title="Risk Profiler Survey Bot") as app:
        gr.Markdown(ui_intro)

        session_id = gr.State(value=lambda: datetime.now().strftime("%Y%m%d%H%M%S%f"))

        domain_select = gr.Dropdown(
            choices=[
                ("Domain 1 - Demographics & Vulnerability Factors", "domain1"),
                ("Domain 2 - WASH (Water, Sanitation, Handwashing)", "domain2"),
                ("Domain 3 - Temporal / Seasonal Factors", "domain3"),
                ("Overall Scoring", "overall"),
            ],
            value="domain1",
            label="Select Domain",
        )

        # -----------------------------
        # Survey UI group
        # -----------------------------
        with gr.Group(visible=True) as survey_group:
            chatbot = gr.Chatbot(label="Survey Conversation", height=450)

            with gr.Row():
                msg = gr.Textbox(
                    placeholder="Type your answer here and press Enter...",
                    scale=4,
                    show_label=False,
                )
                submit_btn = gr.Button("Send", variant="primary", scale=1)

            with gr.Row():
                new_survey_btn = gr.Button("New Survey", variant="secondary")
                clear_btn = gr.Button("Clear Chat", variant="secondary")

        # -----------------------------
        # Overall scoring UI group
        # -----------------------------
        with gr.Group(visible=False) as overall_group:
            gr.Markdown("## Overall Scoring\nSelect one result file from each domain, then generate the final overall result.")

            with gr.Row():
                overall_d1_file = gr.Dropdown(
                    choices=initial_d1_choices,
                    value=initial_d1_choices[0][1] if initial_d1_choices else None,
                    label="Select Domain 1 Result",
                    interactive=True,
                )
                overall_d2_file = gr.Dropdown(
                    choices=initial_d2_choices,
                    value=initial_d2_choices[0][1] if initial_d2_choices else None,
                    label="Select Domain 2 Result",
                    interactive=True,
                )
                overall_d3_file = gr.Dropdown(
                    choices=initial_d3_choices,
                    value=initial_d3_choices[0][1] if initial_d3_choices else None,
                    label="Select Domain 3 Result",
                    interactive=True,
                )

            with gr.Row():
                refresh_overall_btn = gr.Button("Refresh Result Files", variant="secondary")
                overall_generate_btn = gr.Button("Generate Overall Result", variant="primary")

            overall_output = gr.HTML("<div>Select files and click <b>Generate Overall Result</b>.</div>")

        gr.Markdown(ui_instructions)

        async def handle_submit(message, history, session_id, domain_id):
            if domain_id == "overall":
                return "", history

            if not history:
                k = (session_id, domain_id)
                sessions[k] = SurveySession(domain_id=domain_id)
                greeting = await sessions[k].get_initial_greeting()
                history = [{"role": "assistant", "content": greeting}]

            result = await chat(message, history, session_id, domain_id)
            return "", result

        async def handle_new_survey(domain_id):
            if domain_id == "overall":
                return [], datetime.now().strftime("%Y%m%d%H%M%S%f")

            new_session_id = datetime.now().strftime("%Y%m%d%H%M%S%f")
            history = await start_survey(new_session_id, domain_id)
            return history, new_session_id

        def refresh_overall_choices():
            d1, d2, d3 = _get_overall_choices()
            return (
                gr.update(choices=d1, value=d1[0][1] if d1 else None),
                gr.update(choices=d2, value=d2[0][1] if d2 else None),
                gr.update(choices=d3, value=d3[0][1] if d3 else None),
            )

        def toggle_mode(domain_id):
            if domain_id == "overall":
                d1, d2, d3 = _get_overall_choices()
                return (
                    gr.update(visible=False),
                    gr.update(visible=True),
                    gr.update(choices=d1, value=d1[0][1] if d1 else None),
                    gr.update(choices=d2, value=d2[0][1] if d2 else None),
                    gr.update(choices=d3, value=d3[0][1] if d3 else None),
                    [],
                )

            return (
                gr.update(visible=True),
                gr.update(visible=False),
                gr.update(),
                gr.update(),
                gr.update(),
                [],
            )

        def handle_generate_overall(d1_file, d2_file, d3_file):
            if not d1_file or not d2_file or not d3_file:
                return "## Overall Scoring Error\n\nPlease select one file from each domain."

            result = generate_overall_result(d1_file, d2_file, d3_file)

            if "error" in result:
                return _format_overall_result(result)

            saved_path = save_overall_result(result)
            return _format_overall_result(result, saved_path=saved_path)

        msg.submit(
            handle_submit,
            inputs=[msg, chatbot, session_id, domain_select],
            outputs=[msg, chatbot],
        )
        submit_btn.click(
            handle_submit,
            inputs=[msg, chatbot, session_id, domain_select],
            outputs=[msg, chatbot],
        )

        new_survey_btn.click(
            handle_new_survey,
            inputs=[domain_select],
            outputs=[chatbot, session_id],
        )
        clear_btn.click(lambda: [], outputs=[chatbot])

        domain_select.change(
            toggle_mode,
            inputs=[domain_select],
            outputs=[
                survey_group,
                overall_group,
                overall_d1_file,
                overall_d2_file,
                overall_d3_file,
                chatbot,
            ],
        )

        refresh_overall_btn.click(
            refresh_overall_choices,
            outputs=[overall_d1_file, overall_d2_file, overall_d3_file],
        )

        overall_generate_btn.click(
            handle_generate_overall,
            inputs=[overall_d1_file, overall_d2_file, overall_d3_file],
            outputs=[overall_output],
        )

    return app


if __name__ == "__main__":
    app = create_app()
    app.launch(
        server_name="127.0.0.1",
        server_port=7860,
        share=False,
        show_error=True,
        theme=gr.themes.Soft(),
    )

    