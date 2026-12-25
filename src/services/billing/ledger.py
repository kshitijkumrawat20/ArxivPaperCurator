"""Credit mutations share the caller's transaction and a locked user profile."""
from src.models.billing import CreditTransaction
from src.models.user_profile import UserProfile


def lock_profile(db, user_id):
    return db.query(UserProfile).filter_by(user_id=user_id).populate_existing().with_for_update().one_or_none()


def record_change(db, profile, delta, tx_type, **fields):
    balance = profile.daily_credits_remaining + delta
    if balance < 0:
        raise ValueError("Insufficient research credits")
    db.add(CreditTransaction(user_id=profile.user_id, delta=delta, balance_after=balance, tx_type=tx_type, **fields))
    profile.daily_credits_remaining = balance
