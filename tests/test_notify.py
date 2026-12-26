from app.notify import parse_max_link


def test_max_bot_started_with_payload():
    upd = {"update_type": "bot_started", "chat_id": 5, "user": {"user_id": 42, "name": "Аня"}, "payload": "code12345"}
    assert parse_max_link(upd) == ("42", "code12345")


def test_max_message_with_code():
    upd = {"update_type": "message_created",
           "message": {"sender": {"user_id": 7}, "body": {"text": "/start abcdefgh1"}, "recipient": {"chat_id": 1}}}
    assert parse_max_link(upd) == ("7", "abcdefgh1")


def test_max_other_updates_ignored():
    assert parse_max_link({"update_type": "bot_started", "user": {"user_id": 1}}) is None
    assert parse_max_link({"update_type": "message_callback"}) is None
