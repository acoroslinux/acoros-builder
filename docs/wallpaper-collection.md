# AçorOS Atlantic wallpaper collection

The shared collection contains 30 images. The XFCE image installs them in
`/usr/share/backgrounds/atlantic` and registers its images in
`/usr/share/xfce4/backdrops` and `/usr/share/images/desktop-base`. The latter
also contains Debian's fallback image, which can determine the folder shown
by XFCE Desktop Settings on the first login. The per-user backdrop defaults
point to `acoros-yaru-dark-default.png` in the collection directory. Both
shared directories use symbolic links to the same image files.
`acoros-yaru-dark-default.png` is the default Yaru Dark wallpaper;
the other images are available alongside it for selection in XFCE.

The default is a near-black Yaru Dark design with restrained coral accents and
the AçorOS mark. Its open left side leaves room for desktop icons.

## Base landscapes

- `acoros-yaru-dark-default.png`
- `atlantic-coast.jpg`
- `atlantic-dusk.jpg`
- `coast-mosteiros-pools.jpg`
- `coast-vila-franca-islet.jpg`
- `island-corvo-calderao.jpg`
- `island-pico-summit.jpg`
- `island-sao-jorge-fajas.jpg`
- `lake-lagoa-do-fogo.jpg`
- `lake-sete-cidades.jpg`
- `night-pico-starry-sky.jpg`
- `volcanic-basalt-coast.jpg`

## Fauna and ocean

- `fauna-corys-shearwaters.jpg`
- `fauna-dolphins.jpg`
- `fauna-mobula-ray.jpg`
- `fauna-priolo.jpg`
- `ocean-sperm-whale.jpg`

## Flora and island life

- `culture-graciosa-windmill.jpg`
- `culture-pico-vineyards.jpg`
- `flora-gorreana-tea.jpg`
- `flora-hydrangea-coast.jpg`
- `flora-laurel-forest.jpg`
- `waterfall-flores.jpg`
- `waterfall-ribeira-caldeiroes.jpg`

## Volcanic places

- `volcanic-algar-do-carvao.jpg`
- `volcanic-furnas.jpg`

## Terceira

| View | File |
| --- | --- |
| Pico da Dona Joana | `island-terceira-pico-da-dona-joana.png` |
| Pico da Dona Joana and Ilhéus das Cabras | `island-terceira-pico-da-dona-joana-ilheus-das-cabras.png` |
| Serra do Cume | `island-terceira-serra-do-cume.png` |
| Serra do Cume after rain | `island-terceira-serra-do-cume-after-rain.png` |

On XFCE, open Desktop Settings and select the collection folder if the
picker opens elsewhere. For other desktops, browse directly to
`/usr/share/backgrounds/atlantic/`. The builder tracks the originals in
`configs/custom_files/backgrounds/`. When adding an image, update the list
here and check the registration hook on a fresh user account.
