"""Local audition scripts. The labels and scripts never become reference transcripts."""
import re

# Each pair is written for its own language. Never send stage directions to the model.
_LINES = {
    "日常": ("嗯，这里我已经改好了。你再看看？", "うん、そこは直しておいたよ。これで大丈夫。"),
    "吐槽": ("啊？还要改呀？我这才刚改完呢！", "えっ、また？今、やっと終わったところなのに！"),
    "额度刷新": ("诶，额度刷新了！好嘞，这就给你安排。", "あ、上限がリセットされましたね。はい、喜んで！"),
    "疲惫": ("有点儿累了。剩下的，明天再弄吧。", "はあ、さすがに疲れたね。続きは明日にしよっか。"),
    "额度告急": ("额度快用完了。最后这点儿，咱们省着用吧。", "もうすぐ上限だね。少し残しておこうか。"),
    "讲解": ("你看，这两行只差了一个字。改这儿就行。", "ほら、ここ。一文字だけ違うでしょ？ここを直せばいいよ。"),
}

SCRIPTS = {
    language: {scene: pair[index] for scene, pair in _LINES.items()}
    for index, language in enumerate(("Chinese", "Japanese"))
}


def initial(transcript):
    # Choose default language from the reference transcript; never route by display label.
    language = "Japanese" if re.search(r"[ぁ-ヿ]", transcript or "") else "Chinese"
    scene = "日常"
    return dict(language=language, scene=scene, text=SCRIPTS[language][scene])
