"""Coverage accounting without fabricating missing geography."""
def coverage(known_entities, expected_entities):
    known={str(x) for x in known_entities}; expected={str(x) for x in expected_entities}
    return {"known":len(known),"expected":len(expected),"missing":len(expected-known),
            "coverage_ratio":round(len(known&expected)/len(expected),4) if expected else 1.0}
