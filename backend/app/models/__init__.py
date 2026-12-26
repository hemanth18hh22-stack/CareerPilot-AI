"""SQLAlchemy ORM models registered on Base.metadata for Alembic discovery."""

from .career_recommendation import CareerRecommendation, RecommendationStatus
from .career_role import CareerRole
from .career_role_skill import CareerRoleSkill, RequirementLevel
from .skill import Skill
from .user import AccountStatus, User
from .user_profile import JobMarket, UserProfile
from .user_skill import SkillSource, UserSkill

__all__ = [
    "AccountStatus",
    "CareerRecommendation",
    "CareerRole",
    "CareerRoleSkill",
    "JobMarket",
    "RecommendationStatus",
    "RequirementLevel",
    "Skill",
    "SkillSource",
    "User",
    "UserProfile",
    "UserSkill",
]
