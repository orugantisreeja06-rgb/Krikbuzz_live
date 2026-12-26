"""Interactive command to reset only match-specific demo data."""

from app.database.connection import get_session_factory
from app.services.demo_match_reset_service import reset_demo_match


def main() -> int:
    confirmation = input(
        "This deletes demo balls, predictions, chat messages, and innings summaries. "
        "Type RESET demo to continue: "
    )
    if confirmation.strip() != "RESET demo":
        print("Reset cancelled; no data changed.")
        return 1

    result = reset_demo_match(get_session_factory())
    print(
        "Demo match reset complete: "
        f"match_created={result.match_created}, "
        f"balls_deleted={result.balls_deleted}, "
        f"predictions_deleted={result.predictions_deleted}, "
        f"chat_messages_deleted={result.chat_messages_deleted}. "
        f"innings_summaries_deleted={result.innings_summaries_deleted}. "
        "User accounts were preserved."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
