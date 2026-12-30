# Reddit Draft — Why accuracy lies on imbalanced datasets (and the 3-step check I wish I learned earlier)

- **Date:** 2026-12-29
- **Pillar:** ML Fundamentals (`ml-fundamentals`)
- **Recommended Targets:** `u/LectureCreative6684`, `r/LearnMachineLearning`, `r/datascience`
- **Suggested Flair:** Guide
- **Provider:** `curated-seed`
- **Title Length:** 88 / 300
- **Body Length:** 1596 / 40000
- **Next Scheduled Pillar:** LLM & RAG From Scratch

## Title

Why accuracy lies on imbalanced datasets (and the 3-step check I wish I learned earlier)

## Ready-to-Post Markdown Body

**TL;DR:** If 98% of your dataset is the negative class, a dummy model that predicts "no" every single time gets **98% accuracy** and catches **zero** real cases. When you're learning ML, checking a baseline + confusion matrix + Precision-Recall curve saves you from chasing fake high scores.

### The intuition

Accuracy treats every mistake as equally expensive. In real ML problems—fraud, churn, rare defects, data-quality alerts—false negatives and false positives almost never cost the same thing.

- **Precision** asks: *When my model flags something, how often is it right?*
- **Recall** asks: *Out of all real positives, how many did my model actually catch?*
- **F1 / PR-AUC** keeps you honest when the positive class is rare.

### Common mistake / gotcha

Using `train_test_split` without checking:
1. Class balance (`stratify=y` for classification)
2. Time order (if the data has timestamps, use a **chronological split** so future rows don't leak into training)
3. Threshold tuning (leaving the default `0.5` cutoff even when your problem favors recall or precision)

### Try this weekend

Take any classification notebook you've already built and run a 3-line sanity check:
- Compare your model against `DummyClassifier(strategy="most_frequent")`
- Print `classification_report(y_test, y_pred)` instead of only `accuracy_score`
- Plot the Precision-Recall curve and test what happens at thresholds `0.3`, `0.5`, and `0.7`

---

**Question for folks learning ML right now:** Which evaluation metric took you the longest to build real intuition for—ROC-AUC, PR-AUC, F1, or calibration?

## Alternative Titles

- Stop trusting accuracy alone when learning classification: a quick PR-AUC/F1 gut check
- The 3-line sanity check I run before trusting any ML classifier score

## Grounded Sources

- (evergreen seed post — upcoming scheduled runs pull fresh arXiv, HN, RSS, and GitHub signals)
