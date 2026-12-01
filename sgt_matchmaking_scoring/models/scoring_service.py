import re
import unicodedata
from odoo import api, models
from odoo.exceptions import UserError

WEIGHTS = {
    "category": 30,
    "industry": 20,
    "event": 20,
    "contact_type": 20,
    "country": 5,
    "product_details": 5,
}

STOP_WORDS = {
    "va", "voi", "cho", "cac", "loai",
    "san", "pham", "cong", "ty", "cung",
    "cap", "dich", "vu", "the", "and",
    "for", "company", "product",
}

def normalize_text(value):
    text = str(value or "").casefold().strip()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("đ", "d")
    return " ".join(re.findall(r"[a-z0-9]+", text))

def split_categories(value):
    categories = re.split(r"[,;|\n]+", str(value or ""))
    return {
        normalize_text(item)
        for item in categories
        if normalize_text(item)
    }

def extract_keywords(value):
    return {
        word
        for word in normalize_text(value).split()
        if len(word) > 2 and word not in STOP_WORDS
    }

def calculate_similarity(text_a, text_b):
    words_a = extract_keywords(text_a)
    words_b = extract_keywords(text_b)

    if not words_a or not words_b:
        return 0.0

    intersection = words_a & words_b
    union = words_a | words_b
    return len(intersection) / len(union)

class MatchmakingScoringService(models.AbstractModel):
    _name = "mm.scoring.service"
    _description = "Matchmaking Scoring Service"

    @api.model
    def calculate_score(self, source, candidate):
        score = 0
        breakdown = {}
        reasons = []

        source_categories = split_categories(source.mm_product_category)
        candidate_categories = split_categories(candidate.mm_product_category)
        common_categories = source_categories & candidate_categories

        if common_categories:
            points = WEIGHTS["category"]
            score += points
            breakdown["category"] = points
            reasons.append(
                "Matching Product Category: "
                + ", ".join(sorted(common_categories))
                + f" (+{points})"
            )
        else:
            breakdown["category"] = 0

        if (
            source.industry_id
            and candidate.industry_id
            and source.industry_id.id == candidate.industry_id.id
        ):
            points = WEIGHTS["industry"]
            score += points
            breakdown["industry"] = points
            reasons.append(
                f"Same Industry: {source.industry_id.name} (+{points})"
            )
        else:
            breakdown["industry"] = 0

        source_event = normalize_text(source.mm_event)
        candidate_event = normalize_text(candidate.mm_event)

        if source_event and candidate_event and source_event == candidate_event:
            points = WEIGHTS["event"]
            score += points
            breakdown["event"] = points
            reasons.append(f"Same Event: {source.mm_event} (+{points})")
        else:
            breakdown["event"] = 0

        source_type = source.mm_type_contact
        candidate_type = candidate.mm_type_contact
        complementary_types = {
            ("buyer", "seller"),
            ("seller", "buyer"),
        }

        if (source_type, candidate_type) in complementary_types:
            points = WEIGHTS["contact_type"]
            score += points
            breakdown["contact_type"] = points
            reasons.append(f"Buyer/Seller compatible (+{points})")
        else:
            breakdown["contact_type"] = 0

        if (
            source.country_id
            and candidate.country_id
            and source.country_id.id == candidate.country_id.id
        ):
            points = WEIGHTS["country"]
            score += points
            breakdown["country"] = points
            reasons.append(
                f"Same Country: {source.country_id.name} (+{points})"
            )
        else:
            breakdown["country"] = 0

        similarity = calculate_similarity(
            source.mm_product_details,
            candidate.mm_product_details,
        )

        if similarity >= 0.30:
            points = WEIGHTS["product_details"]
            score += points
            breakdown["product_details"] = points
            reasons.append(
                f"Similar Product Details ({similarity:.0%}) (+{points})"
            )
        else:
            breakdown["product_details"] = 0

        return {
            "score": score,
            "breakdown": breakdown,
            "reasons": reasons,
        }

    @api.model
    def recommend(self, partner_id, limit=10):
        source = self.env["res.partner"].browse(int(partner_id)).exists()
        if not source:
            raise UserError("Source Contact not found.")

        candidates = self.env["res.partner"].search([
            ("id", "!=", source.id),
            ("active", "=", True),
        ])
        recommendations = []

        for candidate in candidates:
            result = self.calculate_score(source, candidate)
            if result["score"] < 20:
                continue

            recommendations.append({
                "partner_id": candidate.id,
                "name": candidate.display_name,
                "score": result["score"],
                "breakdown": result["breakdown"],
                "reasons": result["reasons"],
            })

        recommendations.sort(
            key=lambda item: (
                -item["score"],
                item["name"].casefold(),
                item["partner_id"],
            )
        )
        return recommendations[:limit]