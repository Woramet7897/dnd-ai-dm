"""Shared availability for travel, town services and rest."""
from fastapi import HTTPException


def activity_lock(player, world):
    if (world.get("combat_state") or {}).get("status") == "active":
        return "ใช้งานไม่ได้ขณะต่อสู้"
    if (player.get("status") == "captive" or world.get("is_imprisoned")
            or (player.get("crime_state") or {}).get("imprisoned")):
        return "ใช้งานไม่ได้ขณะถูกขัง"
    if any(isinstance(world.get(key), dict) or world.get(key) for key in
           ("pending_check", "pending_narration", "pending_state_extraction")):
        return "กลับไปที่ฉากเพื่อจบเทิร์นก่อนทำกิจกรรมอื่น"
    return None


def require_activity(player, world):
    reason = activity_lock(player, world)
    if reason:
        raise HTTPException(400 if (world.get("combat_state") or {}).get("status") == "active" else 409, reason)
