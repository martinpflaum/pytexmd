# Mathematical showcase

This page illustrates how mathematical books and articles look in PyTeXmd. Use the theme selector to preview the same examples in different reading themes.

## Theorems and proofs

::::{admonition} Definition 1.1 — A metric space
:class: pytexmd-admonition definition

A **metric space** is a pair $(X,d)$ where $X$ is a set and $d\colon X\times X\to [0,\infty)$ satisfies the following axioms for all $x,y,z\in X$.

:::{container} pytexmd-enumeration
(1)
: $d(x,y)=0$ if and only if $x=y$.

(2)
: $d(x,y)=d(y,x)$.

(3)
: $d(x,z)\leq d(x,y)+d(y,z)$.
:::
::::

::::{admonition} Theorem 1.2 — Continuity of the distance function
:class: pytexmd-admonition theorem
:name: showcase-theorem

For every metric space $(X,d)$ and every fixed point $a\in X$, the function

$$
f_a\colon X\longrightarrow\mathbb{R},\qquad x\longmapsto d(x,a)
$$

is continuous. In fact,

$$
|f_a(x)-f_a(y)|\leq d(x,y).
$$ (showcase-distance)
::::

:::{admonition} Proof
:class: pytexmd-admonition proof

By the triangle inequality,

$$
d(x,a)&\leq d(x,y)+d(y,a),\\
d(y,a)&\leq d(x,y)+d(x,a).
$$

Combining the two inequalities gives {eq}`showcase-distance`. The desired continuity follows immediately. $\square$
:::

:::{admonition} Example 1.3 — Euclidean distance
:class: pytexmd-admonition example

The usual metric on $\mathbb{R}^n$ is given by

$$
d(x,y)=\sqrt{\sum_{k=1}^n (x_k-y_k)^2}.
$$
:::

## TikZ diagrams

PyTeXmd renders TikZ diagrams from LaTeX. A commutative square can express the identity $g\circ f=k\circ h$.

```{image} showcase-assets/commutative-square.svg
:alt: Commutative square with arrows f, g, h and k
:align: center
:class: only-light
:width: 260px
```

```{image} showcase-assets/commutative-square-dark.svg
:alt: Commutative square with arrows f, g, h and k
:align: center
:class: only-dark
:width: 260px
```

Another common use of TikZ is illustrating geometric ideas. The point $P=(\cos\theta,\sin\theta)$ lies on the unit circle.

```{image} showcase-assets/unit-circle.svg
:alt: Unit circle with angle theta and the projection of point P onto the horizontal axis
:align: center
:class: only-light
:width: 340px
```

```{image} showcase-assets/unit-circle-dark.svg
:alt: Unit circle with angle theta and the projection of point P onto the horizontal axis
:align: center
:class: only-dark
:width: 340px
```

The illustrations are compiled from the {download}`commutative square <showcase-assets/commutative-square.tex>` and {download}`unit circle <showcase-assets/unit-circle.tex>` TikZ sources.

## Equations and tables

The Fourier series of a suitable $2\pi$-periodic function is

$$
f(x)\sim \frac{a_0}{2}+\sum_{n=1}^\infty\bigl(a_n\cos(nx)+b_n\sin(nx)\bigr).
$$ (showcase-fourier)

Equation {eq}`showcase-fourier` uses an infinite series, while the coefficients may also be expressed as integrals.

| Coefficient | Formula |
| --- | --- |
| $a_n$ | $\displaystyle \frac{1}{\pi}\int_{-\pi}^{\pi} f(x)\cos(nx)\,\mathrm{d}x$ |
| $b_n$ | $\displaystyle \frac{1}{\pi}\int_{-\pi}^{\pi} f(x)\sin(nx)\,\mathrm{d}x$ |
