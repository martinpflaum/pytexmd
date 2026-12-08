from pytexmd.file_loader import load_tex_file


def test_subfile_uses_document_body_and_expands_nested_inputs(tmp_path):
    chapters = tmp_path / "chapters"
    chapters.mkdir()
    (tmp_path / "main.tex").write_text(
        r"\begin{document}\subfile{chapters/one}\end{document}", encoding="utf-8"
    )
    (chapters / "one.tex").write_text(
        r"\documentclass[../main.tex]{subfiles}\usepackage{foo}"
        r"\begin{document}Chapter \input{detail}\end{document}", encoding="utf-8"
    )
    (chapters / "detail.tex").write_text("detail", encoding="utf-8")
    result = load_tex_file(str(tmp_path / "main.tex")).content
    assert result == r"\begin{document}Chapter detail\end{document}"


def test_import_context_cycles_repetition_and_literals(tmp_path):
    (tmp_path / "a" / "nested").mkdir(parents=True)
    (tmp_path / "main.tex").write_text(
        "% \\subimport{bad/}{missing}\n"
        r"\verb|\subimport{bad/}{missing}|"
        r"\subimport{a/}{one}\subimport{a/}{one}", encoding="utf-8"
    )
    (tmp_path / "a" / "one.tex").write_text(
        r"ONE\subimport{nested/}{two}\import{a/}{rooted}", encoding="utf-8"
    )
    (tmp_path / "a" / "nested" / "two.tex").write_text(
        r"TWO\subimport{../}{one}", encoding="utf-8"
    )
    (tmp_path / "a" / "rooted.tex").write_text("ROOT", encoding="utf-8")
    result = load_tex_file(str(tmp_path / "main.tex")).content
    assert result.count("ONETWOROOT") == 2
    assert r"% \subimport{bad/}{missing}" in result
    assert r"\verb|\subimport{bad/}{missing}|" in result


def test_missing_directory_import_does_not_use_unrelated_basename(tmp_path):
    (tmp_path / "main.tex").write_text(r"\subimport{missing/}{chapter}", encoding="utf-8")
    (tmp_path / "chapter.tex").write_text("wrong", encoding="utf-8")
    assert load_tex_file(str(tmp_path / "main.tex")).content == ""


def test_macro_declarations_and_dynamic_dependencies_are_preserved(tmp_path):
    declarations = (
        r"\newcommand{\chapterfile}[1]{\import{chapters/}{#1}}"
        r"\renewcommand*\other[2][default]{\input{existing}\subimport{#1}{#2}}"
        r"\def\myfile#1{\include{existing}\IfFileExists{existing}{yes}{no}}"
    )
    dynamic = (r"\input{\filename}\import{\folder}{chapter}\subfile{#1}"
               r"\IfFileExists{#1}{\input{existing}}{no}")
    (tmp_path / "main.tex").write_text(
        declarations + dynamic + r"\input{existing}", encoding="utf-8"
    )
    (tmp_path / "existing.tex").write_text("expanded", encoding="utf-8")
    assert load_tex_file(str(tmp_path / "main.tex")).content == declarations + dynamic + "expanded"
