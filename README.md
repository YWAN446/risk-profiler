# Risk Profiler Survey Bot

Risk Profiler is a **Pydantic AI–powered conversational survey system** designed to collect household-level risk factors related to diarrheal disease and environmental health risks.

The system uses **large language models (LLMs)** to conduct structured surveys through a chat interface and automatically extract responses into structured data for **risk scoring and vulnerability assessment**.

The tool supports both a **command-line interface (CLI)** and a **web-based chat interface using Gradio**.

---

# Features

- Conversational survey powered by LLMs
- Structured data extraction using Pydantic models
- Multi-domain risk assessment framework
- Automatic risk score calculation
- Web-based chat interface (Gradio)
- Command-line survey mode
- Editable survey prompts via Markdown files
- Integrated overall risk scoring across domains

---

# Setup

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Create `.env` file with your OpenAI API key:
```bash
cp .env.example .env
# Edit .env and add your OPENAI_API_KEY
```

# Running the Survey

### Web Interface (Gradio)

Launch the web-based chat interface:
```bash
python app.py
```

Then open http://127.0.0.1:7860 in your browser. Click "New Survey" to begin.

### Command Line Interface

Run the survey in your terminal:
```bash
python main.py
```

# Risk Domains

The Risk Profiler organizes risk factors into three domains. These domains are not interpreted independently. Instead, they serve as inputs to the Overall Scoring module, which produces a final household risk assessment.

## Domain 1 — Demographics & Vulnerability Factors

Weight: 10%

Captures household demographic and biological vulnerability factors, especially for young children.

Key variables:

	•	Number of children under 5 years old
	
	•	Child age (in months)
	
	•	Signs of child malnutrition
	
	•	Presence of elderly household members
	
	•	Presence of immunocompromised members
	
	•	Primary caregiver of young children

## Domain 2 — WASH (Water, Sanitation, and Hygiene)

Weight: 20%

Captures household water, sanitation, and hygiene conditions.

Key variables:

	•	Drinking water source

	•	Water treatment behavior

	•	Water treatment method

	•	Toilet facility type

	•	Handwashing station availability

	•	Soap availability

	•	Handwashing frequency

⸻

## Domain 3 — Environmental & Temporal Risk Factors

Weight: 20%

Captures recent environmental and community-level risk signals.

Key variables:

	•	Recent extreme weather events (heatwave, rainfall, flooding)
	
	•	Timing of most recent event
	
	•	Community diarrhoea reports
	
	•	Water supply interruptions
	
	•	Changes in water storage behavior

## Overall Scoring

The Overall Scoring module is the primary output layer of the system. It integrates all domain inputs into a single interpretable risk score.

---

### Scoring Logic

The final score is computed in two steps:

1. **Baseline Risk (Long-term)**
Baseline = Domain 1 score + Domain 2 score
2. **Adjusted Risk (Short-term multiplier)**
Final Score = Baseline × Domain 3 multiplier

This design reflects:
- **Domain 1 + 2 → structural vulnerability**
- **Domain 3 → short-term environmental shock**

---

### Interpretation Framework

Domain 1 + Domain 2 → Structural vulnerability

Domain 3 → Short-term environmental shock

Final Score → Combined risk assessment

---

### Output Components

The system generates:

	•	Final adjusted risk score

	•	Risk level classification (Low / Moderate / High)

	•	Score breakdown with explicit formula

	•	Interpretation of combined risk

	•	Domain-specific highlights

	•	Short actionable recommendations

---

# Project Structure

```
risk-profiler/
├── app.py                     # Gradio web interface
├── main.py                    # Command-line survey interface
├── util.py                    # Utility functions
│
├── agents/                    # LLM survey agents
│   ├── domain1_agent.py
│   ├── domain2_agent.py
│   └── domain3_agent.py
│
├── models/                    # Pydantic models + scoring logic
│   ├── domain1.py
│   ├── domain2.py
│   └── domain3.py
│
├── overall_scoring/           # Cross-domain scoring module
│   └── overall_scoring.py
│
├── prompts/                   # Prompt templates
│   ├── conversation_system_prompt.md
│   ├── survey_questions_domain1.md
│   ├── survey_questions_domain2.md
│   ├── survey_questions_domain3.md
│   ├── extraction_system_prompt.md
│   └── validation_system_prompt.md
│
├── survey_results/            # Saved JSON outputs
│
├── requirements.txt
└── .env.example
```

# Customizing Prompts

All survey logic is controlled via Markdown prompts in the prompts/ directory:

	•	conversation_system_prompt.md — interaction style

	•	survey_questions_*.md — survey content

	•	extraction_system_prompt.md — structured data extraction

	•	validation_system_prompt.md — answer validation + follow-ups

# Output

Survey responses are saved as structured JSON files in survey_results/.

Outputs include:

	•	Household demographics

	•	WASH indicators

	•	Environmental exposures

	•	Domain-level risk scores

	•	Final aggregated risk score

## Future Improvements

Planned extensions for the system include:

	•	More personalized recommendation generation

	•	Improved follow-up question logic

	•	Enhanced validation robustness

	•	Dashboard for population-level analysis

	•	Integration with epidemiological risk models

## License

This project is for academic research and educational purposes.
