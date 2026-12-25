"""The only words a prompt on the quote card may hold: ordinary ones, none of them a well-known name of a person or a company.

A list of what is allowed fails safe: a lowercase client name, a code name or a word in another language isn't on it, so
the prompt is never offered. Words about money, contracts, health, hiring and customers are left out on purpose, and so
are ordinary words that are also well-known names (mark, bill, apple, stripe, orange, monday) or likely code names (kitten,
magic). Add a word only if it is dull everywhere.
"""
from __future__ import annotations

import re

WORDS = frozenset("""
a about above actually add added after again ages ago ah aha ahh all almost alone already alright also always am amazing an
and another answer any anymore anyone anything anyway anywhere apparently are aren't around as ask asked at attempt awesome
awful aww back background bad badly basically be beautiful because bed been before begging begin behind being believe best
better between beyond big bigger biggest bit black blame blank blue boring boss both bottom boy brain break breaking breathe
brilliant bring bro broke broken brother brown bruh buddy bug buggy bugs build building built bunch but button buttons by bye
call calm came can can't cannot card cards care careful cat center centre chance change changed changes changing chat check cheers
chief chill choose clean cleaner clear clearly clever click clicking close closer code coffee cold color colors colour
colours come comes coming comment comments complain complete completely compile computer confused confusing cookie cool corner correct
correctly could couldn't course crap crash crashed crashes crashing crazy cry crying curious cute damn dance dark day days dead
dear decent deep definitely delete deleted despite did didn't die died difference different dinner do does doesn't dog doing don't
done developer developers dot double doubt down dramatic dream drink drop dropdown dude dumb each earlier early easier easy eat edge edit either else empty
end ended engineer engineers enough entire error errors even evening ever every everyone everything everywhere exact exactly excellent except excited
excuse exist exists expect expected explain explode extra eye eyes face fail failed failing fails fair fairly fake fall family fancy
fantastic far fast faster father favorite favourite feel feeling feels felt few file files final finally find fine finish finished
first fix fixed fixes fixing font footer for forever forget forgot forgive form fourth free fresh friend friends from
front full fully fun funny future game gave genius gentle get gets getting give gives giving glad go god goes going gone
gonna good goodbye goodness got gotta grateful gray great green grey grid grumpy guess guy guys had hadn't haha hahaha half hand hands
happen happened happening happens happy hard harder has hasn't hate have haven't having he head header hear heart hehe hell hello
help helped helpful helping her here here's hero hey hi hidden hide him his hmm hold holy home honest honestly hope hoping horrible
hot hour hours how how's huge huh human hundred hungry hurry hurts i i'd i'll i'm i've icon icons idea ideas idiot idk if ignore image
images imagine immediately impossible impressed impressive in incredible indeed inside instead interesting into invisible is isn't it it'd
it'll it's its itself job joke joking junior just keep keeps kept kid kidding kids kill kind kinda knew know known knows lah
last late later laugh lazy least leave leaving left legend legendary less let let's letter level lie lies life light like liked likes line
lines list listen literally little live living lmao load loading loads local logic lol long longer look looked looking looks loop loose
lose losing lost lot lots loud love loved lovely loves low luck lucky lunch machine mad made make makes making man many
marry mate matter maybe me mean means meant meh menu merge mess messed messing messy middle midnight might mind mine minute minutes
miracle miss missed missing mistake mobile mom moment month moon more morning most mother mouse move moved moves moving much
must my myself name nap near nearly need needed needs neither never new next nice nicely nicer night no nobody noise none nonsense noo
nope normal not nothing notice now nowhere number numbers obvious obviously odd of off oh ok okay old omg on once one ones only oof oops
open opened opens or order other our ours out outside over own page pages pain painful panic part party pass passed
passes passing past pc peace people perfect perfectly perhaps person phone pick picked piece pink pixels pizza place plan
plans play please pls plz point polite pop possible possibly power pray prefer pretend pretty probably problem problems promise
proper properly proud pull purple push pushed put question questions quick quickly quiet quite random rather read reading
ready real realize really reason red refresh regret relax remember remove removed repeat replace reply rest restart result results retry
return revert rewrite right rip rock rotate round row rows ruin ruined run running runs sad safe said same save saved saw say saying
says scared screen screenshot screw scroll second seconds secret see seem seems seen send senior sense serious seriously set several shake shall
shame she shh ship shipped short shorter should shouldn't shout show showed showing shown shows shut side sigh sign silly
simple simpler simply since sing single sir sit size skip sleep sleeping sleepy slow slower slowly small smaller smart smile smooth
snack so soft some somebody somehow someone something sometimes somewhere soon sooner sorry sort soul sound sounds space speak special
spell spend spin spinner stand start started starting starts stay step steps still stop stopped story straight
strange strong stuck stuff stupid style such suck sucks sudden suddenly suggest sunday super supposed sure surely surprise
surprised swear sweet swear tab table take taken takes taking talk talking tea tell telling ten terminal terrible terribly test tested
testing tests text than thank thanks thankyou that that'd that'll that's the their them then there there's these they they'll they're
they've thing things think thinking third this those though thought thousand three through throw thrown tidy till time times tiny tired
title to today together told tomorrow tonight too took top total totally touch tough trash tried trouble true truly trust truth try trying
turn turned tv twice two type typed typing typo ugh ugly um un understand undo unless until up update updated us use used useful useless
user uses using usual usually vibe vibes version very view wait waiting wake walk wall wanna want wanted wants warm was wasn't waste wasted
watch water way ways we we'd we'll we're we've weather website week weekend weeks weird well went were weren't what what's whatever wheel
when where where's whether which while white who who's whoa whole why wide width wild win window winner wish with without woah woke won't
wonder wonderful word words work worked working works world worry worse worst worth would wouldn't wow wrap write writing written wrong
wrote wtf xd yay yeah year years yellow yep yes yesterday yet yikes you you'd you'll you're you've your yours yourself yum zero """.split())

_WORD_RX = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*")
_STRETCHED_RX = re.compile(r"(.)\1{2,}")


def _known(word: str) -> bool:
    if word in WORDS:
        return True
    # "pleaaase" and "sooo", typed for effect
    short = _STRETCHED_RX.sub(r"\1", word)
    return short != word and (short in WORDS or _STRETCHED_RX.sub(r"\1\1", word) in WORDS)


def all_plain(text: str) -> bool:
    """Whether every word is on the list, whatever its capitals."""
    return all(_known(w.lower().replace("\u2019", "'")) for w in _WORD_RX.findall(text))
