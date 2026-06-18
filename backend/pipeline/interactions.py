def check_interactions(medications):
    """
    MVP interaction checker.

    Later:
    - RxNav Interaction API
    - DrugBank
    - First Databank
    - Medi-Span

    For now, return a structured response.
    """

    return {
        "interaction_count": 0,
        "interactions": [],
        "severity": "none"
    }
