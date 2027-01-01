"""SQLAlchemy ORM models registered on Base.metadata for Alembic discovery."""

from .auth_identity import AuthIdentity, AuthProvider
from .auth_session import AuthSession
from .career_recommendation import CareerRecommendation, RecommendationStatus
from .career_role import CareerRole
from .career_role_skill import CareerRoleSkill, RequirementLevel
from .chat_conversation import ChatConversation, ConversationStatus
from .chat_message import ChatMessage, MessageRole
from .knowledge_chunk import EMBEDDING_DIMENSION, KnowledgeChunk
from .knowledge_source import (
    KnowledgeSource,
    KnowledgeSourceStatus,
    KnowledgeSourceType,
)
from .learning_path import DifficultyLevel, LearningPath, LearningPathStatus
from .learning_path_item import LearningItemStatus, LearningPathItem
from .message_citation import MessageCitation
from .skill import Skill
from .skill_gap_analysis import AnalysisStatus, SkillGapAnalysis
from .skill_gap_item import GapSeverity, GapStatus, SkillGapItem
from .user import AccountStatus, User
from .user_profile import JobMarket, UserProfile
from .user_skill import SkillSource, UserSkill

__all__ = [
    "AccountStatus",
    "AnalysisStatus",
    "AuthIdentity",
    "AuthProvider",
    "AuthSession",
    "CareerRecommendation",
    "CareerRole",
    "CareerRoleSkill",
    "ChatConversation",
    "ChatMessage",
    "ConversationStatus",
    "DifficultyLevel",
    "EMBEDDING_DIMENSION",
    "GapSeverity",
    "GapStatus",
    "JobMarket",
    "KnowledgeChunk",
    "KnowledgeSource",
    "KnowledgeSourceStatus",
    "KnowledgeSourceType",
    "LearningItemStatus",
    "LearningPath",
    "LearningPathItem",
    "LearningPathStatus",
    "MessageCitation",
    "MessageRole",
    "RecommendationStatus",
    "RequirementLevel",
    "Skill",
    "SkillGapAnalysis",
    "SkillGapItem",
    "SkillSource",
    "User",
    "UserProfile",
    "UserSkill",
]
