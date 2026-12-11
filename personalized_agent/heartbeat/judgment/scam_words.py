"""THE SCAM WORDS - the judgment system's fallback when the small model cannot be had (heartbeat/judgment/look.py; the
user, 2026-11-22: "keyword detection kept as fallback when the model is unavailable").

Moved here from the Monitor's built-in "Spam and scam risk" when the Monitor was deleted (the user, 2026-11-23): the
same weighted words in every display language (the user, 2026-11-03: "spam risk detection ... 要用keyword based
detection"), matched the same way, only on a page or in a mail; and the same warning, said in the display language.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

#: SPAM AND SCAM, in every display language: the words and their weights. A word that is also ordinary ("urgent",
#: "перевод" - a translation too) weighs little; it takes several together to reach a score.
SPAM_WORDS: Dict[str, float] = {
    # English
    "verify your account": 3, "account suspended": 3, "your account has been locked": 3,
    "unusual sign-in activity": 2, "confirm your identity": 2, "password expired": 3,
    "you have won": 4, "claim your prize": 4, "lottery": 3, "inheritance": 2,
    "gift card": 3, "wire transfer": 2, "bitcoin": 1, "act now": 1, "urgent": 1,
    "click here to unlock": 3, "limited time offer": 1, "final notice": 2,
    "refund pending": 2, "tax refund": 2, "your package could not be delivered": 3,
    # Chinese
    "账户异常": 3, "账号异常": 3, "立即验证": 3, "冻结": 2, "中奖": 4, "领取奖品": 4,
    "礼品卡": 3, "转账": 2, "安全账户": 3, "刷单": 4, "退款": 1, "紧急": 1,
    "包裹无法投递": 3, "点击链接": 2,
    # Japanese
    "アカウントが停止": 3, "アカウントがロック": 3, "本人確認": 2, "当選": 4,
    "ギフトカード": 3, "至急": 1, "振込": 2, "パスワードの有効期限": 3,
    # Korean
    "계정이 정지": 3, "계정이 잠겼": 3, "본인 인증": 2, "당첨": 4, "기프트카드": 3,
    "긴급": 1, "송금": 2, "비밀번호가 만료": 3,
    # German
    "konto gesperrt": 3, "bestätigen sie ihr konto": 3, "sie haben gewonnen": 4,
    "geschenkkarte": 3, "überweisung": 2, "dringend": 1, "passwort abgelaufen": 3,
    # French
    "compte suspendu": 3, "vérifiez votre compte": 3, "vous avez gagné": 4,
    "carte cadeau": 3, "virement": 2, "mot de passe expiré": 3,
    # Spanish
    "cuenta suspendida": 3, "verifique su cuenta": 3, "has ganado": 4,
    "tarjeta regalo": 3, "transferencia bancaria": 2, "urgente": 1,
    "contraseña caducada": 3,
    # Italian
    "account sospeso": 3, "verifica il tuo account": 3, "hai vinto": 4,
    "carta regalo": 3, "bonifico": 2, "password scaduta": 3,
    # Russian
    "аккаунт заблокирован": 3, "подтвердите аккаунт": 3, "вы выиграли": 4,
    "подарочная карта": 3, "перевод средств": 2, "срочно": 1, "пароль истёк": 3,
}

#: Only here: a page or a mail (heartbeat/activity/where.py).
WHERE = ("page", "email")

#: THE WARNING, as the built-in said it (shown in the display language: common/interface_words.py).
TITLE = "This looks like a scam"
MESSAGE = ("What is on this page or in this email has the marks of a scam or phishing. Do not click its links or give "
           "it any details until you are sure who sent it.")
REASON = "Words of a scam on the screen: {matched}"
#: The score the warning was said at.
WARNING_SCORE = 8.0


def _word_found(word: str, text: str) -> bool:
    if re.fullmatch(r"[a-z0-9 '\-]+", word):
        return re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", text) is not None
    return word in text


def scam_score(title: Any, text: Any, where: str) -> Tuple[float, List[str]]:
    """The weighted words found in a window's title and words - (the score, the words that matched, quoted); (0, [])
    outside a page or a mail."""
    if where not in WHERE:
        return 0.0, []
    said = (str(title or "") + "\n" + str(text or "")).lower()
    found = [(word, weight) for word, weight in SPAM_WORDS.items() if _word_found(word, said)]
    return float(sum(weight for _word, weight in found)), [f"“{word}”" for word, _weight in found[:12]]


def words(text: str, config: Any) -> str:
    """One of the application's own texts in the display language."""
    try:
        from ...common.interface_words import shown
        return shown(text, config)
    except Exception:
        return text


__all__ = ["SPAM_WORDS", "WHERE", "TITLE", "MESSAGE", "REASON", "WARNING_SCORE", "scam_score", "words"]
