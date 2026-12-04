from app.compliance import human_reasons, is_opt_out, normalize_phone, redact, strip_quoted_reply


def test_redact_removes_contacts():
    t = redact("Пишите на sales@pack.ru или звоните +7 (843) 123-45-67, 8 900 111 22 33")
    assert "@" not in t and "123" not in t and "111" not in t
    assert t.count("[телефон]") == 2


def test_opt_out_detection():
    assert is_opt_out("Не пишите нам больше")
    assert is_opt_out("Нет, спасибо, не актуально")
    assert is_opt_out("Отпишите нас")
    assert not is_opt_out("Цена 12 рублей, партия от 1000 шт.")


def test_human_reasons():
    assert "речь о договоре" in human_reasons("Пришлём договор на подпись")
    assert "речь о предоплате или оплате" in human_reasons("Работаем по 100% предоплате")
    assert "просят созвониться" in human_reasons("Давайте созвонимся завтра")
    assert human_reasons("Цена 10 рублей") == []


def test_strip_quoted_reply():
    body = "Цена 10 ₽\nСроки 5 дней\n\nПн, 1 дек. 2026 г. в 10:00, Ромашка <a@b.ru> пишет:\n> Здравствуйте"
    assert strip_quoted_reply(body) == "Цена 10 ₽\nСроки 5 дней"


def test_normalize_phone():
    assert normalize_phone("8 (900) 111-22-33") == "79001112233"
    assert normalize_phone("+7 900 111 22 33") == "79001112233"
