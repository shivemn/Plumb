# Plumb on 100 new GitHub projects

The [catalog](unseen.txt) is disjoint from the previous survey by repository and
commit. It excludes the regression, launch and confirmation sets by repository
name. We chose projects for coverage and assigned a language, a single primary
project type and a topic expression before scoring. Some projects have several
roles. The first pass measures performance on unseen projects. The second pass
checks fixes on the same snapshots and is subject to tuning bias.

## Results

| Measure | First pass | After fixes |
|---|---:|---:|
| Completed reports with Markdown, JSON and an offline summary | 100/100 | 100/100 |
| Project type matches the catalog | 73/100 | 83/100 |
| Expected language present | 99/99 | 99/99 |
| Topic expression in offline summary | 87/100 | 88/100 |
| At least one cross-file path | 57/100 | 57/100 |
| At least two linked calls in one path | 33/100 | 33/100 |
| At least one conditional outcome or calculation | 66/100 | 65/100 |
| Both a path and a decision or calculation | 52/100 | 52/100 |
| At least one matched workspace member | 24/100 | 24/100 |
| At least one import between workspace members shown | 0/100 | 15/100 |
| At least one HTTP handler located | 20/100 | 20/100 |
| At least one public API fact | 27/100 | 29/100 |
| Selected cross-file paths | 438 | 438 |
| Individual calls in these paths | 738 | 738 |
| Selected decisions and calculations | 405 | 403 |
| Median distinct files cited in report text | 29.0 | 29.0 |
| File references verified against paths and line bounds | 16,439 | 16,786 |

A path is a selected sequence of static calls. A route can be a single step.
A decision describes one branch inside a function. These counts do not measure
total runtime paths, business requirements or semantic accuracy. A topic
expression can match a project name alone. A valid link can point at the
wrong definition. The audit checks line bounds, distinct files on each hop,
continuity between hops and paired evidence for rules.

## Source review

- In Django, the admin formset helper calls modelformset_factory, which calls
  formset_factory. The paginator raises EmptyPage for numbers below one.
- Fiber's hasBodySource calls Buffer, which calls ReadRequest.
- Werkzeug exposed a link to an overload stub. The resolver now skips Python
  overload declarations when looking up an implementation.
- A bundled JavaScript asset in mdBook produced an irrelevant calculation.
  The scan skips minified filenames and dense JavaScript. In projects dominated
  by unsupported languages, helpers may still supply most of the examples.
- A benchmark server or a CI container can distract from a package's purpose.
  The follow-up filters auxiliary paths and checks more package entry points.

These are spot checks. A workspace match means at least one explicit member
was found. Plumb does not resolve every build system, method dispatch or
dynamic import. Results use public archives with history disabled. Symlinks
and files excluded from Git archives are absent. No downloaded project code
runs. The summaries use browser TextRank, with no hosted model evaluation.

## Reproduction

Use Node and the core Python environment. Keep the ignored .plumb/survey
directory across both runs. Run from the repository root. First use
[the frozen first-pass analyzer](https://github.com/shivemn/Plumb/commit/18a3a55f).

    python eval/snapshots.py --unseen
    python eval/survey.py unseen --unseen --refresh

Then use the revision containing these results and the same snapshots.

    python eval/survey.py followup --unseen --refresh
    python eval/unseen_results.py

## Pinned results

Both project types are listed. The remaining columns count selected paths,
decisions and calculations, workspace presence and HTTP handlers after fixes.

| Project | Language | Expected | First | After | Paths | Rules | Workspace | Routes |
|---|---|---|---|---|---:|---:|---|---:|
| [django/django](https://github.com/django/django/tree/75c356457b9c742933124e6dc2eb7422135c5c30) | python | library | service | service | 10 | 10 | – | 0 |
| [pallets/werkzeug](https://github.com/pallets/werkzeug/tree/0f43c6ebd426039e4b99ec22535c2c8a2ec2f69f) | python | library | library | library | 10 | 10 | – | 0 |
| [encode/uvicorn](https://github.com/encode/uvicorn/tree/2a9369d442e16d565f51f70d3520dfd7cfcbc87b) | python | cli | cli | cli | 5 | 10 | – | 0 |
| [bottlepy/bottle](https://github.com/bottlepy/bottle/tree/4bf4816ab20852a333c72a535b8b8579b4043522) | python | library | library | library | 0 | 1 | – | 0 |
| [huggingface/huggingface_hub](https://github.com/huggingface/huggingface_hub/tree/92130e5993de59938bdaaae9f8998e4bec6053f1) | python | library | cli | cli | 10 | 10 | – | 0 |
| [marshmallow-code/marshmallow](https://github.com/marshmallow-code/marshmallow/tree/91094c2c2ce05ac4a1a3f8d4748843e6c928d3a4) | python | library | library | library | 2 | 6 | – | 0 |
| [python-babel/babel](https://github.com/python-babel/babel/tree/1da47fd7743091d72161e03367aef4be1498d080) | python | library | library | library | 10 | 10 | – | 0 |
| [python-poetry/poetry](https://github.com/python-poetry/poetry/tree/3e3f1827b91d1c9b11be8fe6a8bcdb59732d2bfe) | python | cli | library | library | 0 | 10 | – | 0 |
| [pytest-dev/pytest](https://github.com/pytest-dev/pytest/tree/1ea3d2a3d4b1d1f58907e2764291d3149d44c242) | python | cli | library | library | 10 | 10 | – | 0 |
| [psf/requests-html](https://github.com/psf/requests-html/tree/075ac162dc62fc532037df0d98954ab840a97516) | python | library | cli | cli | 0 | 1 | – | 0 |
| [jazzband/django-debug-toolbar](https://github.com/jazzband/django-debug-toolbar/tree/86e95b023ff280bfb86f7924ab8373eeb867c310) | python | library | library | library | 10 | 8 | – | 0 |
| [encode/django-rest-framework](https://github.com/encode/django-rest-framework/tree/b905818fc23a9fa3d4d8ddce77d424fd24b8d87a) | python | library | service | service | 9 | 10 | – | 0 |
| [jpadilla/pyjwt](https://github.com/jpadilla/pyjwt/tree/0d231bfe088fc9af9a102ad04533daa50cbb2ac5) | python | library | service | library | 3 | 6 | – | 0 |
| [agronholm/anyio](https://github.com/agronholm/anyio/tree/f1a3414779fe762f05995071aa8d793d97a88eb1) | python | library | library | library | 10 | 10 | – | 0 |
| [dateutil/dateutil](https://github.com/dateutil/dateutil/tree/b06a4e661a5439e7214497413363c81686d8e1e0) | python | library | library | library | 3 | 10 | – | 0 |
| [flask-restful/flask-restful](https://github.com/flask-restful/flask-restful/tree/88cce53a8cd65830bf1815185a42ba24e5db78c6) | python | library | library | library | 3 | 5 | – | 0 |
| [miguelgrinberg/microblog](https://github.com/miguelgrinberg/microblog/tree/a975ef64864354867c88e0ed3a17ba7d17dca752) | python | service | service | service | 8 | 3 | – | 27 |
| [cookiecutter-flask/cookiecutter-flask](https://github.com/cookiecutter-flask/cookiecutter-flask/tree/e5666c23a633b5b6fcb0dc2cfda2441d7f885727) | python | service | service | service | 0 | 2 | – | 5 |
| [testdrivenio/fastapi-react](https://github.com/testdrivenio/fastapi-react/tree/e01168769ad3713454e35a1e2b560d185dc805de) | python | service | service | service | 0 | 0 | – | 5 |
| [tiangolo/uvicorn-gunicorn-fastapi-docker](https://github.com/tiangolo/uvicorn-gunicorn-fastapi-docker/tree/c93bb25d29df09a5a19ebaa4ea533aa6c63b637e) | python | service | service | service | 0 | 0 | – | 1 |
| [testdrivenio/fastapi-crud-async](https://github.com/testdrivenio/fastapi-crud-async/tree/4fa7ae952ece61e228135285de1b6a5ff65a1dc8) | python | service | service | service | 0 | 1 | – | 6 |
| [testdrivenio/flask-on-docker](https://github.com/testdrivenio/flask-on-docker/tree/c51257d182ad9c1e1b5f6addb633f74a358c0f71) | python | service | service | service | 0 | 0 | – | 4 |
| [testdrivenio/django-on-docker](https://github.com/testdrivenio/django-on-docker/tree/26be9cd5f891734425e4fe754d6340b92180b471) | python | service | service | service | 0 | 0 | – | 0 |
| [testdrivenio/fastapi-sqlmodel-alembic](https://github.com/testdrivenio/fastapi-sqlmodel-alembic/tree/b9f78641513d78ec89954b140efc7ba16a50d1de) | python | service | service | service | 0 | 0 | – | 3 |
| [zhanymkanov/fastapi_production_template](https://github.com/zhanymkanov/fastapi_production_template/tree/8e82353ff3430c77fb77ead7de0d680f0229a667) | python | service | service | service | 0 | 1 | – | 1 |
| [gothinkster/flask-realworld-example-app](https://github.com/gothinkster/flask-realworld-example-app/tree/4b95fb2227dfeb5dd1a45d89b2bf48630b93fd28) | python | service | service | service | 0 | 2 | – | 19 |
| [gothinkster/koa-knex-realworld-example](https://github.com/gothinkster/koa-knex-realworld-example/tree/602e234139c453825eb3939cf24bdf00fc164e0e) | javascript | service | service | service | 5 | 0 | – | 0 |
| [hagopj13/node-express-boilerplate](https://github.com/hagopj13/node-express-boilerplate/tree/179ae84efec61b14206d0305d941daed6c6d07f9) | javascript | service | service | service | 2 | 0 | – | 0 |
| [sahat/hackathon-starter](https://github.com/sahat/hackathon-starter/tree/45829bbb98dfd3468163cecfcac7712d79a447a5) | javascript | service | service | service | 1 | 3 | – | 91 |
| [goldbergyoni/nodebestpractices](https://github.com/goldbergyoni/nodebestpractices/tree/dc3d60c29d5483d9ea99cf261bbd6203516a2ba7) | - | docs | service | small | 0 | 0 | – | 1 |
| [expressjs/response-time](https://github.com/expressjs/response-time/tree/3bd2651ea7fcf409ea780954e3113b3aaa0feb84) | javascript | library | small | library | 0 | 0 | – | 0 |
| [nestjs/nest-cli](https://github.com/nestjs/nest-cli/tree/41e5a799561c628be4a136f90c9916e0a3b3704a) | typescript | cli | cli | cli | 10 | 1 | – | 0 |
| [lujakob/nestjs-realworld-example-app](https://github.com/lujakob/nestjs-realworld-example-app/tree/c1c2cc4e448b279ff083272df1ac50d20c3304fa) | typescript | service | service | service | 0 | 3 | – | 0 |
| [brocoders/nestjs-boilerplate](https://github.com/brocoders/nestjs-boilerplate/tree/9620f159eefe38f47747d02ab162852367c5472c) | typescript | service | service | service | 10 | 2 | – | 0 |
| [nestjs/nest](https://github.com/nestjs/nest/tree/3d76b0f3e17fe37598e603a929767e581e448309) | typescript | library | service | website | 10 | 2 | yes | 2 |
| [trpc/trpc](https://github.com/trpc/trpc/tree/cc244082da130563811707d8d3bd0bbfef1c99dd) | typescript | library | library | library | 10 | 8 | yes | 0 |
| [honojs/hono](https://github.com/honojs/hono/tree/f740898a125172f74040fcbd6d75f3f5d1ea624e) | typescript | library | service | library | 10 | 3 | yes | 4 |
| [fastify/fastify-cli](https://github.com/fastify/fastify-cli/tree/19394a607d16082fc546e94843e5821b97468a15) | javascript | cli | cli | cli | 10 | 1 | – | 0 |
| [expressjs/cors](https://github.com/expressjs/cors/tree/5317ebe670db2aaebc1d496eb5d33493deefb3ed) | javascript | library | small | library | 0 | 0 | – | 0 |
| [expressjs/body-parser](https://github.com/expressjs/body-parser/tree/ce0ae132c13fc9d38ee19e4abaa41575408ba3fa) | javascript | library | library | library | 4 | 1 | – | 0 |
| [expressjs/morgan](https://github.com/expressjs/morgan/tree/b1272e70812dbc504321eeb5a43d14b0822c150d) | javascript | library | library | library | 0 | 1 | – | 0 |
| [expressjs/session](https://github.com/expressjs/session/tree/0c0badc3596a839dfabc7f651eb312e7edd6be9f) | javascript | library | library | library | 0 | 1 | – | 0 |
| [expressjs/cookie-parser](https://github.com/expressjs/cookie-parser/tree/1f2a3a2037c4efe01605e064e7cc326008be7287) | javascript | library | library | library | 0 | 0 | – | 0 |
| [expressjs/compression](https://github.com/expressjs/compression/tree/0f9707417bd53d41a319fce8bdb80dfa08b435c8) | javascript | library | library | library | 0 | 0 | – | 0 |
| [expressjs/multer](https://github.com/expressjs/multer/tree/2c380d06cdaacc68bbef8b36244493a3d33d6b88) | javascript | library | library | library | 1 | 1 | – | 0 |
| [vercel/swr](https://github.com/vercel/swr/tree/8148ef012fd5b317d1e8ec2da4b2ca0673f63c0f) | typescript | library | library | library | 10 | 2 | yes | 0 |
| [tanstack/query](https://github.com/tanstack/query/tree/40991b1632e48d50b43c0016fdf4253bd78bc62e) | typescript | library | service | service | 10 | 10 | yes | 0 |
| [tanstack/table](https://github.com/tanstack/table/tree/3535584592d438396b69a9cf2379bf1524fff32d) | typescript | library | library | library | 10 | 10 | yes | 0 |
| [vuejs/core](https://github.com/vuejs/core/tree/f6d7e14af7f5c581dff512dc510a6b3be4de25fa) | typescript | library | library | library | 10 | 10 | yes | 0 |
| [vuejs/pinia](https://github.com/vuejs/pinia/tree/f2077c78fa8825cb8a6e2e433c25783aedb91395) | typescript | library | library | library | 7 | 3 | yes | 0 |
| [vuejs/router](https://github.com/vuejs/router/tree/6e02e859c3ad9d87f7befd2e63620796fcf41fc0) | typescript | library | library | library | 10 | 10 | yes | 0 |
| [sveltejs/kit](https://github.com/sveltejs/kit/tree/f9d091c463882f9df7fe654dcfeb2f533df8d6f1) | javascript | library | library | library | 10 | 10 | yes | 0 |
| [remix-run/react-router](https://github.com/remix-run/react-router/tree/0cdfce8f8ce17b8cacf7fdc5ce1cdb09d16237ea) | typescript | library | service | service | 10 | 10 | yes | 4 |
| [preactjs/preact](https://github.com/preactjs/preact/tree/de320a8d1ddda6a1b67713479366f9d66c236ff9) | javascript | library | library | library | 8 | 7 | – | 0 |
| [lit/lit](https://github.com/lit/lit/tree/42d7d267dfecb5aeb5c72207a162b42027f9961a) | typescript | library | library | library | 10 | 6 | yes | 0 |
| [solidjs/solid](https://github.com/solidjs/solid/tree/27da372c49e8f7f28b71329ebb7654a8d0b197d7) | typescript | library | library | library | 10 | 10 | yes | 0 |
| [floating-ui/floating-ui](https://github.com/floating-ui/floating-ui/tree/799dfa3c01a50f6e777ea5bf543e5d9865f4cc9c) | typescript | library | library | library | 10 | 10 | yes | 0 |
| [emotion-js/emotion](https://github.com/emotion-js/emotion/tree/b882bcba85132554992e4bd49e94c95939bbf810) | typescript | library | library | library | 10 | 8 | yes | 0 |
| [changesets/changesets](https://github.com/changesets/changesets/tree/1cba7cacb18f766654a8e1a77b6f31f35763c95b) | typescript | cli | library | library | 10 | 10 | yes | 0 |
| [vitest-dev/vitest](https://github.com/vitest-dev/vitest/tree/eb03e649296d7eb08716bb824542d7056e13d74d) | typescript | cli | service | library | 10 | 5 | yes | 0 |
| [sharkdp/hyperfine](https://github.com/sharkdp/hyperfine/tree/c5161524980522320c7d3425e714cc0965a869a5) | rust | cli | cli | cli | 7 | 0 | – | 0 |
| [rust-lang/cargo](https://github.com/rust-lang/cargo/tree/6467ce41c65e55eaef372dbd8bb1ad48fc1988c0) | rust | cli | cli | cli | 0 | 1 | yes | 0 |
| [rust-lang/rustfmt](https://github.com/rust-lang/rustfmt/tree/79acf688f6ac68105a16cfe65d50a9db9274e460) | rust | cli | cli | cli | 0 | 0 | – | 0 |
| [tokio-rs/axum](https://github.com/tokio-rs/axum/tree/b04b2988591c79793d964ebdac2b50e88eccc648) | rust | library | unknown | library | 0 | 0 | yes | 0 |
| [tokio-rs/tokio](https://github.com/tokio-rs/tokio/tree/5fb19a83dcd29e63fbd1c185c3a478607b67bd67) | rust | library | unknown | unknown | 0 | 0 | yes | 0 |
| [clap-rs/clap](https://github.com/clap-rs/clap/tree/275db34ea9ac56b0f07bba784ab77a535bb492cc) | rust | library | unknown | library | 0 | 0 | yes | 0 |
| [actix/actix-web](https://github.com/actix/actix-web/tree/8b0126c9aadad5491990b6fb9600e645ff186567) | rust | library | unknown | library | 0 | 0 | yes | 0 |
| [seanmonstar/reqwest](https://github.com/seanmonstar/reqwest/tree/2d987b7920fd2b1bb8bc2e03888a8d5614e476e8) | rust | library | library | library | 0 | 0 | – | 0 |
| [hyperium/hyper](https://github.com/hyperium/hyper/tree/2a6eef70dfab92c47225e7ed66a22800de2b9ee0) | rust | library | library | library | 0 | 0 | – | 0 |
| [rust-lang/mdBook](https://github.com/rust-lang/mdBook/tree/ec08aaba51ab12e664a52f8e7e988db01482b9af) | rust | cli | cli | cli | 0 | 0 | yes | 0 |
| [gin-contrib/sessions](https://github.com/gin-contrib/sessions/tree/f45df80be37e19026b0bf9d0dcbd28ad8fcf1a28) | go | library | library | library | 10 | 1 | – | 0 |
| [gofiber/fiber](https://github.com/gofiber/fiber/tree/adf3c354ad9f5fd39f330cb83f809c271a05e061) | go | library | library | library | 10 | 10 | – | 0 |
| [go-kit/kit](https://github.com/go-kit/kit/tree/78fbbceece7bbcf073bee814a7772f4397ea756c) | go | library | unknown | library | 10 | 10 | – | 0 |
| [stretchr/testify](https://github.com/stretchr/testify/tree/87a7b9d57689f6579db2da795ab8deeab29cb724) | go | library | library | library | 5 | 10 | – | 0 |
| [go-playground/validator](https://github.com/go-playground/validator/tree/8476ef25776f1a094b2115e2bd5938095ab660f4) | go | library | library | library | 10 | 10 | – | 0 |
| [redis/go-redis](https://github.com/redis/go-redis/tree/dd653819f7b2dd75b462fb3b8f0feb31b1b3bc22) | go | library | service | service | 10 | 10 | – | 0 |
| [prometheus/client_golang](https://github.com/prometheus/client_golang/tree/07a649b587de471c21cbd692ed2a9164a445ff9f) | go | library | unknown | unknown | 10 | 10 | – | 0 |
| [urfave/cli](https://github.com/urfave/cli/tree/4c1724660be5c7dc4bd65e3cc1a686172d2da758) | go | library | library | library | 1 | 10 | – | 0 |
| [charmbracelet/bubbletea](https://github.com/charmbracelet/bubbletea/tree/5fa601554ac54b88b389c6a313866229d1f07bac) | go | library | library | library | 2 | 7 | – | 0 |
| [charmbracelet/lipgloss](https://github.com/charmbracelet/lipgloss/tree/86d5f7af77b19fd9900cbc6d46ea23dd40ea0d55) | go | library | library | library | 5 | 10 | – | 0 |
| [go-echarts/go-echarts](https://github.com/go-echarts/go-echarts/tree/06ba9d3ecb982fa03995dd621aa3de38a914874c) | go | library | unknown | library | 10 | 0 | – | 0 |
| [gothinkster/golang-gin-realworld-example-app](https://github.com/gothinkster/golang-gin-realworld-example-app/tree/de2be2ab883217c609a22b3872f200d9fad9cfb9) | go | service | unknown | service | 9 | 5 | – | 0 |
| [go-chi/render](https://github.com/go-chi/render/tree/14f1cb3d5c2969d6e462632a205eacb6421eb4dc) | go | library | library | library | 0 | 1 | – | 0 |
| [go-chi/cors](https://github.com/go-chi/cors/tree/28a71e8bd43f390472e68844f07da0b4110af2df) | go | library | library | library | 1 | 1 | – | 0 |
| [gin-contrib/cors](https://github.com/gin-contrib/cors/tree/f79bd49e93ff63e9d03d89e5ba4974615eca8722) | go | library | library | library | 1 | 3 | – | 0 |
| [spring-guides/gs-rest-service](https://github.com/spring-guides/gs-rest-service/tree/331517b6d0d187f470523a4386d3ad915cdd5408) | java | service | service | service | 0 | 0 | – | 1 |
| [spring-guides/gs-accessing-data-jpa](https://github.com/spring-guides/gs-accessing-data-jpa/tree/1f837fc6dc9b08bbe84df9785859bc08e2e6b544) | java | service | unknown | unknown | 0 | 0 | – | 0 |
| [spring-guides/gs-serving-web-content](https://github.com/spring-guides/gs-serving-web-content/tree/0f15686e569dd80a0629e3666c619e67e1ee6599) | java | service | service | service | 0 | 0 | – | 1 |
| [spring-guides/gs-spring-boot](https://github.com/spring-guides/gs-spring-boot/tree/38a8f98982d8055279709e1db1278d48be562412) | java | service | service | service | 0 | 0 | – | 2 |
| [spring-guides/gs-validating-form-input](https://github.com/spring-guides/gs-validating-form-input/tree/1bde007f44727f3c21a9882f1c3435ea51de95ad) | java | service | service | service | 0 | 0 | – | 2 |
| [spring-guides/gs-uploading-files](https://github.com/spring-guides/gs-uploading-files/tree/2ba3e872d3abd905481a9970d375d17f0ef86672) | java | service | service | service | 0 | 0 | – | 3 |
| [spring-guides/gs-messaging-jms](https://github.com/spring-guides/gs-messaging-jms/tree/a773b2ce163bcd6b0f41350e5b132a5b160baea3) | java | service | service | service | 0 | 0 | – | 0 |
| [spring-petclinic/spring-petclinic-microservices](https://github.com/spring-petclinic/spring-petclinic-microservices/tree/68549f192d730d9967c6fcde58cdcbb1ffb07e8c) | java | service | service | service | 6 | 0 | yes | 15 |
| [spring-projects/spring-restdocs](https://github.com/spring-projects/spring-restdocs/tree/14bae14552c2a43b687fe24acb11b0127ed3f1a1) | java | library | library | library | 0 | 10 | – | 0 |
| [square/okhttp](https://github.com/square/okhttp/tree/bd178c3dd74b97dafe28c276295403fa475e0e78) | kotlin | library | library | library | 0 | 0 | – | 0 |
| [JetBrains/Exposed](https://github.com/JetBrains/Exposed/tree/6e282810f94495f863b75f51dc0dcd9d56a32573) | kotlin | library | library | library | 0 | 0 | – | 0 |
| [laravel/framework](https://github.com/laravel/framework/tree/82955e4c2cbae290606605ed2c187471b77de22d) | php | library | library | library | 0 | 0 | – | 0 |
| [symfony/console](https://github.com/symfony/console/tree/54eed8e04907295cb6474397d8d69e63ae630414) | php | library | library | library | 0 | 0 | – | 0 |
| [slimphp/Slim](https://github.com/slimphp/Slim/tree/08606f7b0892a232ab199f302961799a5f637bb7) | php | library | library | library | 0 | 0 | – | 0 |
| [django-cms/django-cms](https://github.com/django-cms/django-cms/tree/2cf87898d5562b319bd905e7789d0fd6b5f99c00) | python | library | service | service | 10 | 10 | – | 0 |
