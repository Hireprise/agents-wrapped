"""Please and thank-you in the languages people prompt in.

A count of these is on the page, and prompts without one thank-you make a habit, so whoever thanks the agent in their own
language must be counted. The lists can't be complete: no line on a card may say that someone never did. Left out are
words that mean something else in code or in another language on the list (Danish "tak" is Polish for "yes"), and verb forms
that most requests in a language have anyway, such as the Japanese "kudasai", which are grammar more than manners.
"""
from __future__ import annotations

import re


def _any(words: str, anywhere: str) -> re.Pattern:
    """`words` are whole words; `anywhere` is for scripts that join words or that a word boundary can't split."""
    return re.compile(rf"\b(?:{'|'.join(words.split(', '))})\b|{'|'.join(anywhere.split(', '))}", re.I)


PLEASE_RX = _any(
    "please, pls, plz, por favor, porfavor, porfa, per favor, si us plau, s['’]il (?:te|vous) pla[iî]t, svp, bitte, per favore, per piacere, "
    "alsjeblieft, alstublieft, snälla, vennligst, venligst, vær så snill, prosz[ęe], pros[ií]m, molim, kérlek, légyszi, vă rog, te rog, palun, lūdzu, prašau, "
    "l[üu]tfen, tolong, mohon, làm ơn, vui lòng, pakiusap, tafadhali, kripya, пожалуйста, плиз, будь ласка, моля, молим, παρακαλ[ώω]",
    "(?<![申邀聘])请(?![求假教示]), (?<![申邀聘])請(?![求假教示]), 麻烦[你您], 麻煩[你您], お願い, 부탁, कृपया, দয়া করে, দয়া করে, அருள்கூர்ந்து, தயவு, దయచేసి, ದಯವಿಟ್ಟು, ദയവായി, કૃપા, ਕਿਰਪਾ, "
    "กรุณา, โปรด, من فضلك, لو سمحت, الرجاء, رجاءً, لطفا, لطفاً, براہ کرم, בבקשה, გთხოვ, խնդրում",
)
# "ty" only where it ends a line or goes on as in "ty so much": in code it is a name, and in Polish and Czech it is "you".
THANKS_RX = _any(
    "thanks, thank ?you, thank-you, thank u, thx, thnx, tnx, tysm, cheers, gracias, gràcies, merci, mersi, danke, dankeschön, vielen dank, besten dank, grazie, obrigad[oa], valeu, "
    "bedankt, dank (?:je|u), dankjewel, dankuwel, dankie, tack(?! (?:on|this|that|it)\\b), takk, mange tak, tusind tak, tak for, kiitos, kiitti, takk fyrir, dzi[ęe]ki, dzi[ęe]kuj[ęe], d[ěe]kuj[iu], díky, diky, "
    "[ďd]akujem, vďaka, hvala, köszönöm, köszi, mul[țţt]umesc, aitäh, tänan, paldies, ačiū, te[şs]ekk[üu]r\\w*, sa[ğg] ?ol, terima kasih, makasih, c[ảá]m ơn, salamat, asante, "
    "dhanyavaad, dhanyawad, shukriya, спасибо, спс, благодар[юя], дякую, хвала, мерси, ευχαριστ[ώω]",
    "(?<![.\\w])(?<!and )(?<!use )(?<!run )(?<!with )ty(?=[ .!]*(?:\\n|$)|!| +so much\\b), 谢谢, 謝謝, 感谢, 感謝, 多谢, 多謝, 谢[了啦], 謝[了啦], ありがと, 有難う, 有り難う, 감사(?:합|해|드|요(?![청구약])), 고마워, 고맙, 땡큐, धन्यवाद, शुक्रिया, आभार, "
    "ধন্যবাদ, நன்றி, ధన్యవాద, ಧನ್ಯವಾದ, നന്ദി, આભાર, ਧੰਨਵਾਦ, ขอบคุณ, ขอบใจ, ຂອບໃຈ, អរគុណ, ကျေးဇူး, شكر(?:ا|ًا|اً), شکریہ, ممنون, مرسی, متشکر, تشکر, תודה, მადლობა, շնորհակալ, አመሰግናለሁ",
)
