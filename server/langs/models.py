"""语言档案：把「某种语言的 LaTeX 该怎么排」从代码里搬进数据表。

v1 的做法是把这些写死在两处：
  compile.js:57   engine = variant === 'zh' ? 'xelatex' : 'pdflatex'
  agent.js:490    提示词里用中文描述 "加 ctex、处理 T1 fontenc/lmodern 冲突"
结果就是只能有中文一种对照版。这里改成档案表后，加一种语言 = 加一个 YAML。
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Engine = Literal["pdflatex", "xelatex", "lualatex"]


class LanguageProfile(BaseModel):
    """一种语言排版所需的全部信息。"""

    code: str = Field(description="BCP-47 风格标识，同时作为文件名后缀：main.<code>.tex")
    name_native: str = Field(description="该语言自己的写法，给界面用")
    name_en: str = Field(description="英文名，给界面和提示词用")

    engine: Engine = Field(default="pdflatex", description="编译引擎")

    preamble: list[str] = Field(
        default_factory=list,
        description="要注入 preamble 的行，按顺序插入",
    )
    insert_before: list[str] = Field(
        default_factory=lambda: ["hyperref"],
        description="注入位置必须在这些宏包之前（ctex 必须先于 hyperref，否则书签乱码）",
    )
    remove_packages: list[str] = Field(
        default_factory=list,
        description="与本引擎冲突、需要移除或替换的宏包，写法同 \\usepackage 里的名字",
    )

    rtl: bool = Field(default=False, description="从右向左书写")

    glyph_probe: Optional[str] = Field(
        default=None,
        description=(
            "字形探针。缺字体时 xelatex/lualatex 往往不报错，PDF 里直接是空白或豆腐块，"
            ".log 一个字都不说 —— 编译后拿这串字去 PDF 里查，查不到就说明字体没配好。"
        ),
    )
    fonts_hint: Optional[str] = Field(
        default=None,
        description="字体缺失时给用户看的安装提示",
    )

    term_policy: str = Field(
        default="",
        description="术语约定，进翻译提示词。可被 skill 的 metadata.terms 覆盖",
    )

    @property
    def label(self) -> str:
        """界面上显示的名字：中文 (Chinese)。"""
        if self.name_native == self.name_en:
            return self.name_native
        return f"{self.name_native} ({self.name_en})"

    def tex_name(self, main_tex: str, is_paper_language: bool) -> str:
        """这个语言对应的 .tex 文件名。

        论文本身的语言用主文件名；对照版用 main.<code>.tex。
        """
        if is_paper_language:
            return main_tex
        stem = main_tex[:-4] if main_tex.endswith(".tex") else main_tex
        return f"{stem}.{self.code}.tex"
