# Machine Learning Design

**Phase:** 1 (design); built in Phase 11, with the synthetic generator from Phase 3/5
**Status:** Approved 2026-12-13 (Phase 1)
**Related:** [decisions.md](decisions.md) ADR-014 and ADR-015, [database.md](database.md) §3.9

## 1. Goals and principles

**Goals:** support students early, help the Registrar and instructors prioritize, recommend suitable courses, and give leadership reliable analytics.

**Principles:**
1. **Advisory only.** No score triggers an automatic academic action (holds, probation, grade changes).
2. **Explainable.** Every individual score shows its top contributing factors and model version.
3. **Synthetic first.** Real data only after written authorization, pseudonymization and a separate secured environment (ADR-014).
4. **Honest about limits.** Results on synthetic data validate the pipeline, not real-world accuracy. The UI and model cards say so.
5. **Fairness checked.** Protected attributes are never used as features. Where available, they are used only for fairness evaluation.
6. **Low cost.** scikit-learn on CPU and local MLflow. No paid ML platform.

## 2. Use cases

| Use case | Consumer | Output | Model |
| --- | --- | --- | --- |
| Academic risk detection | Registrar (alerts, ADR-019), instructors (own sections, Q-11), Data & ML Agent | Risk level (low/medium/high) and calibrated probability, per student per section and overall, with top factors | Logistic regression baseline → `HistGradientBoostingClassifier` with calibration |
| Student performance prediction | Registrar (performance review), instructors | Predicted final score range for a section | Gradient-boosted regression plus quantile models for an interval |
| Course recommendation | Students, directly and through the AI assistant's course-planning help | Ranked **eligible** courses with reasons | Content similarity (course text and program fit) + item-to-item co-enrollment, then rule filters |
| University analytics | Admins, department heads | Trends in enrollment, pass rates, attendance, risk distribution | SQL aggregates + simple trend models; small-group suppression (k ≥ 10) |

## 3. Data

### 3.1 Synthetic data generator (`ml/data/synthetic`)

A seeded, documented generator that produces a full synthetic university matching [database.md](database.md):
- **Latent variables per student** (hidden from features): ability, engagement and an external-pressure factor. They drive attendance, submission timeliness, scores and withdrawals, with noise.
- **Course difficulty and instructor grading leniency**, so models cannot assume all sections are equal.
- **Bilingual names and course titles**, clearly fictional.
- **Configurable scenarios:** baseline, high-attrition, grade-inflation. Used to stress-test models.
- **Ground truth for evaluation:** the generator stores the true outcome mechanism, so we can check whether models recover meaningful factors.

The same generator seeds development databases (`make seed`).

### 3.2 Real data (future)

Requirements before real data is used:
1. owner and legal authorization;
2. a pseudonymized export job;
3. a separate ML environment;
4. a documented retention limit;
5. retraining and re-evaluation before any real-data model is promoted.

## 4. Features (point-in-time)

All features are computed **as of a cutoff date**, for example week 4, 8 or 12 of a semester, using only data available at that time. This prevents leakage from the future.

| Group | Examples |
| --- | --- |
| History | Prior cumulative GPA, credits completed, previous withdrawals, repeated courses |
| Load | Current credit load, number of sections, schedule density |
| Engagement | Attendance rate to date, consecutive absences, on-time submission rate, missing submissions, quiz attempts |
| Performance | Released scores to date (normalized per section), score trend |
| Course context | Course historical pass rate, prerequisite grade(s) |

**Excluded as features:** gender, nationality, religion, age, disability, financial status, and any proxy found during fairness review.

## 5. Pipeline

```
synthetic generator / pseudonymized snapshot
        │
        ▼
feature build (point-in-time, versioned) ──▶ dataset version (hash)
        │
        ▼
train (baseline + candidate) ──▶ MLflow: params, metrics, artifacts
        │
        ▼
evaluate: temporal split · metrics · calibration · fairness · stability
        │
        ▼
model card + review (Claude) + owner sign-off ──▶ registry: production
        │
        ▼
serve: nightly batch scoring → Core API (/ml-results) ; what-if endpoint
        │
        ▼
monitor: input drift · prediction drift · outcomes at semester end → retrain
```

- **Code layout:** `ml/features`, `ml/training`, `ml/evaluation`, `ml/serving`, `ml/model-cards`.
- **Reproducibility:** fixed seeds, pinned dependencies, dataset hashes recorded in MLflow. `make ml-train` reruns the whole pipeline.
- **Temporal split:** train on earlier semesters and test on the latest. No random splits across time.

## 6. Evaluation and promotion criteria

| Model | Primary metrics | Must also pass |
| --- | --- | --- |
| Risk | PR-AUC; recall of truly at-risk students at a fixed alert budget (e.g. top 15%); Brier score | Calibration curve review; error-rate gaps across groups within a set tolerance; beats the baseline |
| Performance | MAE; 80% interval coverage | No systematic bias by department or course level |
| Recommendation | Precision@5 against held-out enrollments; catalogue coverage | **Zero** ineligible recommendations (rule filter tests) |
| Analytics | Matches SQL reference figures exactly | Small-group suppression verified |

Numeric thresholds are set in Phase 4/11 once the generator's baseline results are known. They are not invented here.

## 7. Serving

| Interface | Detail |
| --- | --- |
| Nightly batch job | Scores all active enrollments and writes `risk_predictions` and `course_recommendations` through the Core API (`ml_results:write` credential) |
| Alerts | A Core API job creates a `risk_alerts` entry and a Registrar notification when a student's level rises to high |
| What-if endpoint | ML service `POST /predict/performance`, called only by the Core API after RBAC; used by the Registrar during performance review |
| Public API (Core API) | `GET /students/{id}/risk`, `GET /students/{id}/risk/explanation`, `GET /students/{id}/recommendations`, `GET /analytics/metrics/{id}`, all RBAC- and ownership-checked |

Every stored prediction references `ml_models.id`. The UI shows the model version and data source.

## 8. Presentation and ethics

- Risk is shown as a **level with reasons**, such as "attendance down 30% in 3 weeks", never as a bare probability label on a student.
- **Student visibility (Q-07):** default is supportive nudges only, with no score shown.
- The Registrar records the action taken on each alert. This feeds outcome evaluation and avoids "flag and forget".
- Each model has a model card in English with an Arabic summary: purpose, data, features, metrics, fairness results, limits, owner.

## 9. Risks

| Risk | Mitigation |
| --- | --- |
| Synthetic results mistaken for real accuracy | Data-source label on models and UI; real-data gate |
| Self-fulfilling labels (students treated as "at risk") | Advisory use, supportive wording, outcome monitoring |
| Bias through proxies | Fairness evaluation per release; feature review |
| Leakage inflates metrics | Point-in-time features; temporal split; leakage tests |
| Model staleness | Drift monitoring; scheduled retraining each semester |
