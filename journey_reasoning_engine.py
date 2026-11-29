"""Journey reasoning facade combining itinerary evidence and operational constraints."""
class JourneyReasoner:
    def analyze(self, itinerary, weather=None, route=None, knowledge=None):
        return {"points":len(itinerary or []),"weather_attached":bool(weather),
                "route_attached":bool(route),"knowledge_attached":bool(knowledge),
                "recommendation_basis":"evidence_first","plan_b_trigger":bool(weather and any(str(x).lower() in str(weather).lower() for x in ["rain","storm","wind"]))}
