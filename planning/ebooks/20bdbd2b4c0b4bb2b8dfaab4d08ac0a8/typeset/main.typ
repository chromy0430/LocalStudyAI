#import "_style/theme.typ": *
#show: book.with(meta: meta, tokens: theme-tokens, cover: make-cover(meta), toc: true)
#include "chapters/ch-01.typ"
#include "chapters/ch-02.typ"
#include "chapters/ch-03.typ"
#include "chapters/ch-04.typ"
#include "chapters/ch-05.typ"
#include "chapters/ch-06.typ"
#include "chapters/ch-07.typ"
#colophon(meta, TT)