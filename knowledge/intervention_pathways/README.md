# Governed intervention pathways

SAMHSA-style screening, brief intervention, and referral pathways are represented as versioned data.
The generic `PathwayEvaluator` loads pathway steps and entry conditions from these files.

Referral destinations use `resource_provider_ref` only — no hardcoded phone numbers or locations.
