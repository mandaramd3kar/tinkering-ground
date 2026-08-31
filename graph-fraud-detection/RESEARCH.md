# Research and Calibration Notes

## 1. Purpose

The synthetic profile needs external anchors, but no public statistic defines one universal fraud rate for every payment portfolio. Geography, channel, merchant category, authentication, processor controls, reporting method, and whether a measure uses count or value can change the result substantially.

The canonical percentages in this package are therefore scenario assumptions. External sources are used to test order of magnitude, definitions, graph signals, and label timing. They are not copied into the generator as universal truth.

Sources were reviewed on 2026-08-23.

## 2. Primary sources

### ECB and EBA: 2025 report on payment fraud

Source: [2025 report on payment fraud](https://www.ecb.europa.eu/press/intro/publications/pdf/ecb.ebaecb202512.en.pdf)

Use in this design:

- Confirms that payment fraud is a low-base-rate problem at broad portfolio scale.
- Provides count and value perspectives and a warning against treating one rate as sufficient.
- Supports natural-distribution evaluation and precision-recall metrics instead of accuracy.

Limit:

- The report covers its defined European payment population and reporting framework. It does not define a global online-marketplace rate.

### Visa: Visa Acquirer Monitoring Program fact sheet

Source: [VAMP external fact sheet, 2025](https://corporate.visa.com/content/dam/VCOM/corporate/visa-perspectives/security-and-trust/documents/visa-acquirer-monitoring-program-fact-sheet-2025.pdf)

Use in this design:

- Defines a count-based card-not-present monitoring ratio that combines reported fraud and disputes over settled transactions.
- Gives useful order-of-magnitude thresholds for synthetic merchant campaign spikes.
- Motivates separate counts, denominators, dates, and settled-versus-attempted distinctions in metrics.

Limit:

- VAMP is a network monitoring definition, not a direct transaction-level fraud label or a universal model threshold.

### Stripe: risk insights and related payments

Source: [Risk insights](https://docs.stripe.com/radar/reviews/risk-insights)

Use in this design:

- Supports the investigation value of related payments sharing customer, IP, or card attributes.
- Identifies recognizable network patterns such as many cards on one IP and many customers sharing one card.
- Supports a case view that presents shared entities and contextual fraud factors.

Limit:

- The playground does not reproduce Stripe data, models, or network intelligence.

### Stripe: preventing card testing

Source: [Protect yourself from card testing](https://docs.stripe.com/disputes/prevention/card-testing)

Use in this design:

- Supports card-testing scenarios with high retry velocity, many cards, low amounts, and a need for several controls rather than one IP rule.
- Motivates the legitimate subscription-retry confounder and combined rate, device, model, and policy controls.

Limit:

- Thresholds in this package are synthetic defaults and are not presented as Stripe rules.

### Stripe: how disputes work

Source: [How disputes work](https://docs.stripe.com/disputes/how-disputes-work)

Use in this design:

- Supports a delayed-label model in which disputes often remain possible for 120 days and sometimes longer.
- Motivates the separate transaction-activity and label-observation windows.
- Supports event time, discovery time, and mature-versus-operational evaluation views.

Limit:

- Exact deadlines vary by network and circumstance. The synthetic generator uses a bounded 120-day default for reproducibility.

### Stripe: supported Radar attributes

Source: [Supported attributes](https://docs.stripe.com/radar/rules/supported-attributes)

Use in this design:

- Supports velocity windows, account age, failure counts, dispute counts, and time-aware payment attributes as credible row and graph feature families.
- Reinforces that dispute occurrence date and underlying payment date are different concepts.

Limit:

- Feature names and implementation in this package are original contracts, not API compatibility claims.

## 3. Calibration decisions

### Portfolio rate

The profile uses 0.60% planted malicious attempts, 0.12% eventually confirmed fraud, and 0.35% total disputes. This creates:

- A low natural positive rate.
- Prevented and unresolved malicious activity.
- Fraud and non-fraud disputes.
- Enough positives for stable archetype and graph evaluation at five million attempts.

These values describe the synthetic marketplace scenario only.

### Merchant spikes

Selected merchant-months rise to a 1.5%-2.2% fraud-plus-dispute range. The purpose is to create visible local campaigns and threshold crossings while the portfolio remains much lower. The playground must label these as seeded scenarios.

### Label horizon

The system generates transactions for 180 days and observes labels for 120 more days. This permits mature retrospective evaluation while preserving an operational-as-of view.

### Device cardinality

Five million transactions across only hundreds of customer devices would create implausible fan-out and make graph detection trivial. The full population therefore has 350,000 customer devices. The browser shows only 100-300 high-signal nodes for one investigation.

### Class imbalance

Evaluation retains the natural rate. Training can sample negatives for efficiency, but it must use inverse-probability weights and calibrate on untouched validation data.

## 4. Claims the finished application must avoid

- `This is the real-world global fraud rate.`
- `A shared device proves common ownership.`
- `A graph score proves fraud.`
- `One model threshold is appropriate for all merchants.`
- `The synthetic benchmark predicts production performance.`
- `Feature contribution is a causal explanation.`
- `A dispute always means fraud.`

Use `synthetic scenario`, `association`, `risk signal`, `confirmed outcome`, `simulated action`, and explicit denominators instead.

## 5. Future research updates

Before changing the profile:

1. Record the new primary source and access date.
2. State whether the measure is by count or value, attempted or settled, and transaction-, merchant-, or portfolio-level.
3. Preserve the previous profile version.
4. Explain the synthetic design change and expected benchmark effect.
5. Regenerate acceptance baselines under a new profile hash.

