# Plumb on 100 public GitHub projects

This is a development benchmark on fixed snapshots. The sample favors libraries and was used to improve the analyzer. Generalization to other repositories and hosted model accuracy need separate testing.

| Measure | Before | After |
|---|---:|---:|
| Reports with a file guide | 100 | 100 |
| Expected primary project type | 44 | 99 |
| Opening summary contains the selected topic pattern | 31 | 93 |
| Opening summary quotes a project description | 0 | 88 |
| Quoted opening description matches the topic pattern | 0 | 86 |
| Reports with public API facts | 24 | 47 |
| Reports with flow facts | 4 | 4 |
| Reports with public API, flow, command, consumer, scheduled job or HTTP route evidence | 42 | 58 |
| File evidence references checked | 9,534 | 10,212 |
| Missing paths or invalid line ranges | 0 | 0 |
| Median distinct files cited in report text | 19.5 | 20 |
| Median guide items | 14 | 15 |

## Method

The baseline was commit ce8dba5. Each row in [survey.txt](survey.txt) records a repository, an expected language (or a dash for documentation), a primary project type, a case-insensitive topic pattern, and a commit. The labels and patterns were chosen before scoring. Some projects combine a library and CLI. The table scores just one primary type.

The runner uses the same pinned GitHub source archives on both passes, with the real analyzer, evidence-only report generator, Markdown renderer and browser TextRank summary. It replaces the Git fetch, tracked file list and shallow-history flag with the equivalent archive inputs. Git history, issues, hosted models, API availability and checkout success are outside this comparison. Archives omit symlinks and can omit tracked files via export-ignore. The public-apis archive, for instance, excludes README.md.

The topic check is a rough coverage signal. A name or path can match without explaining behavior, and a good paraphrase can miss the pattern. The quoted description check looks only at the attributed opening excerpt. Package descriptions and README prose are maintainer claims. A reference check confirms a fact ID exists and its file and line bounds resolve. It cannot prove the wording is true. Coverage counts measure the presence of evidence, not API or route recall.

To rerun, use the project's Python environment with Plumb installed and Node on PATH. From the repository root run `python eval/snapshots.py` once, then `python eval/survey.py after --refresh`. Keep the snapshots under the ignored .plumb/survey directory. To reproduce the baseline, run those same evaluation scripts with the baseline version of the installed analyzer and web/assets/summary.js, using the tag before. Use a different tag for a new run.

## What the examples showed

Of the 100 labels, 73 are libraries, 11 command-line tools, eight services, five websites and three documentation projects. There are 15 language labels plus documentation. The small service sample limits conclusions about request tracing.

- In google/uuid the old live explanation only mentioned a test workflow. The revised analysis indexes exported Go functions and the project description. This only covers top-level functions in the root package. It does not resolve every method or build constraint.
- In pallets/itsdangerous an earlier AI answer implied that base64_decode could return text. The [source](https://github.com/pallets/itsdangerous/blob/672971d6/src/itsdangerous/encoding.py) says it returns bytes. Plumb now retains short explicit return statements and asks the model to avoid inferring types from names.
- Rich's formatting decorator used to look like a command group. Fastify's integration server was mistaken for an application route. The updated analysis distinguishes those examples from product entry points.
- In public-apis/public-apis the pinned [archive exclusions](https://github.com/public-apis/public-apis/blob/7551f699/.gitattributes) remove the README. The offline classification remains unknown. Plumb now recognizes long root guides with only maintenance scripts when the README is present.
- The first p-limit explanation described concurrency correctly. A later live answer invented a constructor and chained method absent from the [documented API](https://github.com/sindresorhus/p-limit/blob/a8a6fbec/readme.md#usage). The verifier now checks call expressions against the signatures in the cited statements. This check is syntactic and cannot prove general semantic accuracy.

A missing topic match does not always indicate a poor explanation. For example, the ItsDangerous package description says what it lets users do in plain language. The topic pattern looks for signing or tampering. A match alone also cannot show that a report explains the project in depth.

## Per-project results

Links point to the exact revisions. Topic columns refer to the opening summary. Files and guide counts refer to the updated report.

| Repository | Expected | Before | After | Topic before | Topic after | Files | Guide |
|---|---|---|---|---|---|---:|---:|
| [pallets/flask](https://github.com/pallets/flask/tree/49943b5a94413a530761350f04e896f76e8d620e) | library | cli | library | no | yes | 20 | 17 |
| [pallets/click](https://github.com/pallets/click/tree/656c391b60c93f2cb052967f7e9c66a8d678900d) | library | library | library | no | yes | 17 | 10 |
| [psf/requests](https://github.com/psf/requests/tree/76dfda3dbbe33933fa68700320ad889a3b97aa6a) | library | library | library | no | yes | 26 | 12 |
| [encode/httpx](https://github.com/encode/httpx/tree/e347fb5e93b91f7cf63a575f595f33db8d90fe20) | library | library | library | yes | yes | 18 | 12 |
| [encode/starlette](https://github.com/encode/starlette/tree/a82d6354056b4a4e6454d95868677077b7fbb60d) | library | library | library | no | yes | 19 | 13 |
| [pallets/jinja](https://github.com/pallets/jinja/tree/b09c8735acaa4c2672efd24a254c417c161c0ded) | library | library | library | yes | yes | 20 | 12 |
| [pallets/itsdangerous](https://github.com/pallets/itsdangerous/tree/672971d66a2ef9f85151e53283113f33d642dabd) | library | library | library | yes | yes | 16 | 11 |
| [pallets/markupsafe](https://github.com/pallets/markupsafe/tree/4e111271b1494995708a9e878a10829b5e10c7ba) | library | library | library | yes | yes | 14 | 12 |
| [python-attrs/attrs](https://github.com/python-attrs/attrs/tree/89350d09c3756e115917cf5c472cdb1313a239fd) | library | library | library | no | yes | 20 | 12 |
| [pydantic/pydantic](https://github.com/pydantic/pydantic/tree/779f9c03144d2732b0d7ec792b6a6507525ae098) | library | library | library | no | yes | 35 | 28 |
| [fastapi/typer](https://github.com/fastapi/typer/tree/22c3b597b15ea3d154108adaff709ac3de299fcb) | library | service | library | no | yes | 21 | 19 |
| [httpie/cli](https://github.com/httpie/cli/tree/5b604c37c6c67e18e7c3e9aee6c88a8c22b98345) | cli | cli | cli | yes | yes | 37 | 17 |
| [psf/black](https://github.com/psf/black/tree/c518f0f3ee40638905451910a193891d7d969e77) | cli | service | cli | no | yes | 29 | 24 |
| [pypa/pipx](https://github.com/pypa/pipx/tree/0804e40807c333b5fac3a3432747054ae26eed91) | cli | cli | cli | no | yes | 28 | 31 |
| [nsidnev/fastapi-realworld-example-app](https://github.com/nsidnev/fastapi-realworld-example-app/tree/029eb7781c60d5f563ee8990a0cbfb79b244538c) | service | service | service | yes | yes | 30 | 13 |
| [gothinkster/django-realworld-example-app](https://github.com/gothinkster/django-realworld-example-app/tree/29c9d42831fa0cfc5a4aa7561f674396eacf20a2) | service | service | service | yes | yes | 18 | 7 |
| [pallets-eco/flask-sqlalchemy](https://github.com/pallets-eco/flask-sqlalchemy/tree/80ac6ef26bd12a6b5472a494d541a7d2442a38a4) | library | library | library | yes | yes | 15 | 12 |
| [fastapi/full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template/tree/19245037d83a87900fa78a23940a315cc98c8cc4) | service | service | service | yes | yes | 42 | 29 |
| [simonw/llm](https://github.com/simonw/llm/tree/57caccaf48cd7cac0db6b8c20d38d2d24bb1e077) | cli | cli | cli | no | yes | 17 | 18 |
| [Textualize/rich](https://github.com/Textualize/rich/tree/7d1483398facc2a90e7dd247cf5a355980fb2d97) | library | cli | library | no | yes | 26 | 16 |
| [expressjs/express](https://github.com/expressjs/express/tree/43fca52d28a422c8be48fd489cbd4f2d6152bab6) | library | library | library | no | yes | 15 | 17 |
| [koajs/koa](https://github.com/koajs/koa/tree/87a110705c2e108d30cc87bb8e4468eb34904e45) | library | library | library | no | yes | 19 | 15 |
| [fastify/fastify](https://github.com/fastify/fastify/tree/780cf49b660e916baa11987846d081b24f49f24f) | library | service | library | no | yes | 21 | 18 |
| [axios/axios](https://github.com/axios/axios/tree/ff6f62894640782779f6aeefdc752f02acbed3b4) | library | library | library | no | yes | 29 | 26 |
| [chalk/chalk](https://github.com/chalk/chalk/tree/96a79b9fd859b1d0b9e2d2a6ea53803262f22a7f) | library | library | library | no | yes | 9 | 13 |
| [sindresorhus/ora](https://github.com/sindresorhus/ora/tree/413994cb92cc3e895203ac02dae7aa7b75c01e76) | library | library | library | no | yes | 7 | 12 |
| [sindresorhus/got](https://github.com/sindresorhus/got/tree/4167819633e1f340d1279e35a9996676dcbbc35f) | library | library | library | no | yes | 20 | 20 |
| [sindresorhus/p-limit](https://github.com/sindresorhus/p-limit/tree/a8a6fbec4e0e866d6d779b10889bb4f5567e70eb) | library | library | library | yes | yes | 8 | 13 |
| [sindresorhus/slugify](https://github.com/sindresorhus/slugify/tree/99b35c2b0d6ccfad2b96ba9ce6997c6365b9a4b7) | library | library | library | yes | yes | 6 | 13 |
| [ai/nanoid](https://github.com/ai/nanoid/tree/194748e3074ecf4252bde95afabf28141b83aade) | library | cli | library | no | yes | 15 | 17 |
| [tj/commander.js](https://github.com/tj/commander.js/tree/6d7d1143f1a681dae2116f216cf255212a6208f8) | library | library | library | no | yes | 17 | 16 |
| [motdotla/dotenv](https://github.com/motdotla/dotenv/tree/4c5450405612e4368e0d46d44da01942cf22a707) | library | cli | library | no | yes | 17 | 17 |
| [juliangarnier/anime](https://github.com/juliangarnier/anime/tree/271ec6787976305647d63cb4d406a8b3ca4fe447) | library | website | library | no | yes | 27 | 19 |
| [lukeed/clsx](https://github.com/lukeed/clsx/tree/925494cf31bcd97d3337aacd34e659e80cae7fe2) | library | library | library | no | yes | 13 | 19 |
| [gothinkster/node-express-realworld-example-app](https://github.com/gothinkster/node-express-realworld-example-app/tree/30b68e1e881462b2f4164ea09ab4c4f5699c7b0b) | service | service | service | yes | yes | 25 | 18 |
| [gothinkster/react-redux-realworld-example-app](https://github.com/gothinkster/react-redux-realworld-example-app/tree/ee72eba4056392c95a27bc48d385d3f54ba38a18) | website | library | website | yes | yes | 15 | 18 |
| [gothinkster/vue-realworld-example-app](https://github.com/gothinkster/vue-realworld-example-app/tree/d461064469586211b0d9c87457e47093e8e6116e) | website | website | website | yes | yes | 20 | 21 |
| [nestjs/typescript-starter](https://github.com/nestjs/typescript-starter/tree/3096ee7ccefed9afab2835f903ea9ad0956d62c5) | service | small | service | no | yes | 10 | 12 |
| [gothinkster/angular-realworld-example-app](https://github.com/gothinkster/angular-realworld-example-app/tree/a7a19c511b0b25aab1d929a4c0fe6ba55aaeff5c) | website | library | website | yes | yes | 22 | 17 |
| [sveltejs/template](https://github.com/sveltejs/template/tree/5b3da65ea310f98480c5258af97ff4d5c6f9d5b0) | website | library | website | no | yes | 8 | 15 |
| [reduxjs/redux](https://github.com/reduxjs/redux/tree/82edd722b27385c2a42713d4ce4b30c8cf512b5b) | library | library | library | no | yes | 29 | 29 |
| [colinhacks/zod](https://github.com/colinhacks/zod/tree/a68a1aee7b3b4c189bac19680dd6f0a1ac9e9e9f) | library | service | library | no | yes | 37 | 34 |
| [date-fns/date-fns](https://github.com/date-fns/date-fns/tree/a9739fb3e5384a810e90d7376446f6d84ecc5029) | library | service | library | yes | yes | 34 | 27 |
| [immerjs/immer](https://github.com/immerjs/immer/tree/f7ed8c8f61d4bff2b91ad4876dcd36b4514ed8bc) | library | website | library | no | yes | 29 | 27 |
| [pmndrs/zustand](https://github.com/pmndrs/zustand/tree/e76346b36c1e29e4de747996748fda3b22cda6d9) | library | library | library | no | yes | 23 | 15 |
| [go-chi/chi](https://github.com/go-chi/chi/tree/7a71d40988a63728d8a700c0667325ed29fd3933) | library | unknown | library | no | yes | 30 | 20 |
| [gin-gonic/gin](https://github.com/gin-gonic/gin/tree/fb80bbdcf8d22f4e2fdc49adaae49ea2b58509f7) | library | unknown | library | no | yes | 28 | 15 |
| [labstack/echo](https://github.com/labstack/echo/tree/207d69645f7c30977d507021d4cf68d604fdaca1) | library | unknown | library | no | yes | 29 | 17 |
| [gorilla/mux](https://github.com/gorilla/mux/tree/db9d1d0073d27a0a2d9a8c1bc52aa0af4374d265) | library | unknown | library | no | yes | 12 | 10 |
| [gorilla/websocket](https://github.com/gorilla/websocket/tree/e064f32e3674d9d79a8fd417b5bc06fa5c6cad8f) | library | unknown | library | no | yes | 11 | 7 |
| [spf13/cobra](https://github.com/spf13/cobra/tree/7e347144575b042e329f09a3d14110197f6d293a) | library | unknown | library | no | yes | 18 | 11 |
| [spf13/viper](https://github.com/spf13/viper/tree/15bdf584bbf4b13f4234e0e8c196235b4898da7d) | library | unknown | library | no | yes | 24 | 15 |
| [sirupsen/logrus](https://github.com/sirupsen/logrus/tree/4d34fabd0cbaa2c5a8b0d2cb21ad7adc7ffc23f8) | library | unknown | library | no | yes | 22 | 12 |
| [go-sql-driver/mysql](https://github.com/go-sql-driver/mysql/tree/5c4921318b01c71a9a7f940d0680b100484fc708) | library | unknown | library | no | yes | 17 | 11 |
| [google/uuid](https://github.com/google/uuid/tree/2d3c2a9cc518326daf99a383f07c4d3c44317e4d) | library | unknown | library | no | yes | 14 | 6 |
| [tidwall/gjson](https://github.com/tidwall/gjson/tree/718891ce1824e5552c6309ce30c5b2de0b1c71e4) | library | unknown | library | no | yes | 5 | 7 |
| [joho/godotenv](https://github.com/joho/godotenv/tree/97a2850142438b3c357c1d3439e325181afdcc1d) | library | unknown | library | no | yes | 10 | 10 |
| [rakyll/hey](https://github.com/rakyll/hey/tree/5626f79b8698df6daf9b25799c9805c6acc96740) | cli | service | cli | no | yes | 10 | 12 |
| [mikefarah/yq](https://github.com/mikefarah/yq/tree/bb231cbac3b8809f1304271c1c906b5d48eee51f) | cli | service | cli | no | yes | 25 | 19 |
| [junegunn/fzf](https://github.com/junegunn/fzf/tree/9438a918fbdefe05b1ead1fcfe598d906c3011f1) | cli | service | cli | no | yes | 29 | 16 |
| [BurntSushi/byteorder](https://github.com/BurntSushi/byteorder/tree/26fab7072f690578170fec7dc1563d8a7b0e15a6) | library | library | library | yes | yes | 6 | 11 |
| [rust-lang/regex](https://github.com/rust-lang/regex/tree/fde4946d4a3cb367338a21493ec91ec7106a12b4) | library | library | library | yes | yes | 34 | 35 |
| [serde-rs/json](https://github.com/serde-rs/json/tree/fb0e0849a5f39efdf2847519d762fd130ec9f290) | library | library | library | yes | yes | 20 | 22 |
| [dtolnay/anyhow](https://github.com/dtolnay/anyhow/tree/d31ea48146d747359f550c4df79914b9c75aeefe) | library | library | library | no | yes | 10 | 11 |
| [dtolnay/thiserror](https://github.com/dtolnay/thiserror/tree/03042ace0b96464ee6a5798763cda772a06b1259) | library | library | library | no | yes | 14 | 17 |
| [rust-random/rand](https://github.com/rust-random/rand/tree/8833a502d339ae0a6a2be6272d5404a5b6eb8d54) | library | library | library | no | yes | 20 | 21 |
| [sharkdp/bat](https://github.com/sharkdp/bat/tree/486090bdb6aa222eef5fe41dc5d7b10315ba0ba2) | cli | unknown | cli | yes | yes | 25 | 20 |
| [sharkdp/fd](https://github.com/sharkdp/fd/tree/d5e53849ce96ee1dd8a9a8daa50942bc820d7811) | cli | unknown | cli | yes | yes | 21 | 23 |
| [BurntSushi/ripgrep](https://github.com/BurntSushi/ripgrep/tree/3e85c6c148fdce38a99ceeb9d2780dc7b03b4a4f) | cli | unknown | cli | no | yes | 34 | 37 |
| [casey/just](https://github.com/casey/just/tree/debd90f78f42da6b74bfd405435ed4c9fe5d84dd) | cli | service | cli | no | yes | 27 | 27 |
| [jhy/jsoup](https://github.com/jhy/jsoup/tree/d90d57521d931db7bf7ee464a4c0a1a9293db088) | library | library | library | yes | yes | 19 | 9 |
| [google/gson](https://github.com/google/gson/tree/e44a74aa314719656369f5f6773fe0d358f8a8cd) | library | library | library | no | yes | 29 | 17 |
| [square/retrofit](https://github.com/square/retrofit/tree/419f9897e01df5f59ae6a9a1b4e1d0b604a2d161) | library | website | library | no | yes | 36 | 19 |
| [square/moshi](https://github.com/square/moshi/tree/fda59acd68a0fc884c16f659fcaa899d67d3e7ec) | library | unknown | library | yes | yes | 28 | 15 |
| [Kotlin/kotlinx.coroutines](https://github.com/Kotlin/kotlinx.coroutines/tree/c4b492a719ab8e944c183cb7f00d8ba494fc2715) | library | unknown | library | no | yes | 25 | 16 |
| [spring-projects/spring-petclinic](https://github.com/spring-projects/spring-petclinic/tree/3be767b4d6ebde5e331302c546d31a3e6884737c) | service | service | service | yes | yes | 24 | 10 |
| [spring-petclinic/spring-petclinic-rest](https://github.com/spring-petclinic/spring-petclinic-rest/tree/476026ae8bc519b197bc70d55f936b3c6449972d) | service | service | service | yes | yes | 24 | 10 |
| [apache/commons-lang](https://github.com/apache/commons-lang/tree/24ccdf9ceaf99f175a814333e8f065ced845fd55) | library | library | library | yes | yes | 17 | 7 |
| [junit-team/junit4](https://github.com/junit-team/junit4/tree/890f3c972647de378f25e7271d8fbbd9d3456b79) | library | library | library | yes | yes | 26 | 10 |
| [zxing/zxing](https://github.com/zxing/zxing/tree/85cc1f1b45303502ebf9a83faa73a981de2439b0) | library | library | library | no | no | 40 | 18 |
| [ramsey/uuid](https://github.com/ramsey/uuid/tree/1c03c79ec6e1a47abf10d8b6f4473352197cd0c1) | library | unknown | library | no | yes | 15 | 15 |
| [Seldaek/monolog](https://github.com/Seldaek/monolog/tree/b68d165f6e9fe355967ea5d59da48cb0985b25bd) | library | unknown | library | no | yes | 5 | 11 |
| [guzzle/guzzle](https://github.com/guzzle/guzzle/tree/fbc5dc33a2e3acbac915b72caa9a61340c4103e4) | library | unknown | library | no | yes | 12 | 14 |
| [briannesbitt/Carbon](https://github.com/briannesbitt/Carbon/tree/718bd5fd3f78802fbaffa6dd045c5856cfa0f8f9) | library | unknown | library | no | yes | 11 | 12 |
| [laravel/laravel](https://github.com/laravel/laravel/tree/238e7861b16b8ee97a20488fc239e4c614e2793e) | service | website | service | yes | yes | 18 | 23 |
| [sinatra/sinatra](https://github.com/sinatra/sinatra/tree/2e3f79139154b8bfdaad7ad516f35dcb0e70446a) | library | unknown | library | no | no | 19 | 11 |
| [ruby/json](https://github.com/ruby/json/tree/4667f57f1a5a41fb1db2f02ffbef623463e7dec5) | library | unknown | library | yes | yes | 23 | 12 |
| [heartcombo/devise](https://github.com/heartcombo/devise/tree/05811fb8366edd08874111d0f6fb44543e1c91ef) | library | unknown | library | no | yes | 17 | 15 |
| [rspec/rspec-core](https://github.com/rspec/rspec-core/tree/aec5f49485d97908183dbe790a7fefb8baaa8091) | library | unknown | library | no | no | 23 | 14 |
| [jekyll/minima](https://github.com/jekyll/minima/tree/4de322363fca5927e6f4012cb94f6dad69ab5e6c) | website | unknown | website | no | no | 14 | 11 |
| [nlohmann/json](https://github.com/nlohmann/json/tree/7c4236557e831964dcac573dab98effe7a90796c) | library | unknown | library | no | yes | 25 | 17 |
| [fmtlib/fmt](https://github.com/fmtlib/fmt/tree/0dc52999e668a2628fa3174287b1c8457de921d9) | library | unknown | library | no | no | 21 | 11 |
| [DaveGamble/cJSON](https://github.com/DaveGamble/cJSON/tree/6d9f2443ab071f86e5d9b43025a40929ec41c46c) | library | unknown | library | no | yes | 16 | 11 |
| [madler/zlib](https://github.com/madler/zlib/tree/3a4e51569cbdf19726935cd308e69d395d051935) | library | unknown | library | no | yes | 25 | 15 |
| [JamesNK/Newtonsoft.Json](https://github.com/JamesNK/Newtonsoft.Json/tree/52fa3aef1f2cadcd3a3f874251eddc98d3efbbaa) | library | unknown | library | yes | yes | 19 | 12 |
| [Alamofire/Alamofire](https://github.com/Alamofire/Alamofire/tree/e2b7fd322870326a017e5612c99d66862e4256d2) | library | unknown | library | no | yes | 20 | 13 |
| [elixir-plug/plug](https://github.com/elixir-plug/plug/tree/d3c95ac29ed86a38e439e9ae28573897b917c02f) | library | unknown | library | no | yes | 14 | 13 |
| [sindresorhus/awesome](https://github.com/sindresorhus/awesome/tree/bc98e517ddca672f55f9857d714fc3ea3c3540b2) | docs | docs | docs | no | no | 5 | 4 |
| [public-apis/public-apis](https://github.com/public-apis/public-apis/tree/7551f6995220a668f7720d8f128ccc698379fbde) | docs | unknown | unknown | no | no | 8 | 4 |
| [github/gitignore](https://github.com/github/gitignore/tree/2dd7806f98e9d52e8568c52afe126c0721f38dcf) | docs | unknown | docs | yes | yes | 6 | 3 |
