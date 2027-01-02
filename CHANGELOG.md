# Changelog

## [0.11.0](https://github.com/KLTsai/next-is-you/compare/v0.10.0...v0.11.0) (2027-01-02)


### Features

* end a visit when removal leaves nobody who can hear from it ([#567](https://github.com/KLTsai/next-is-you/issues/567)) ([05e7e34](https://github.com/KLTsai/next-is-you/commit/05e7e34cdb49b58b0f9e5dca4a53678c71eb6a3a))
* let the captain resume LINE sending from the paused-service panel on every environment ([#535](https://github.com/KLTsai/next-is-you/issues/535)) ([7f816bf](https://github.com/KLTsai/next-is-you/commit/7f816bfd32c0c52aabe2d80e124db17f815e967e))
* list ended visits separately and let the backend choose card actions ([#537](https://github.com/KLTsai/next-is-you/issues/537)) ([6a814c4](https://github.com/KLTsai/next-is-you/commit/6a814c4e4daca2bc17910577f49817d627b966b8))
* return a visit to draft and tell the family when its doctor moves rooms on the day ([#549](https://github.com/KLTsai/next-is-you/issues/549)) ([8e99ded](https://github.com/KLTsai/next-is-you/commit/8e99ded917a7ebd22f7633691339369be5daefca))
* send a cancelled reminder kind again for the corrected clinic ([#523](https://github.com/KLTsai/next-is-you/issues/523)) ([8a3aa96](https://github.com/KLTsai/next-is-you/commit/8a3aa96ab6fc6843b4d5ce29ae604c0597a28f92))
* stop every read of a hospital that refuses, until the captain clears it ([#538](https://github.com/KLTsai/next-is-you/issues/538)) ([be90f30](https://github.com/KLTsai/next-is-you/commit/be90f30f97009b012051e189421d08c46a73de9e))
* tell the organizer about a visit problem on LINE, with one final notice ([#532](https://github.com/KLTsai/next-is-you/issues/532)) ([959d723](https://github.com/KLTsai/next-is-you/commit/959d72304f3f32a4d52346b2e127238e8c8557c2))
* tell the organizer about clinic card problems on the visit day ([#548](https://github.com/KLTsai/next-is-you/issues/548)) ([05237a9](https://github.com/KLTsai/next-is-you/commit/05237a967d0b1ba2dda995bc316d8500bf20dbd5))


### Bug Fixes

* keep a clinic picked on the visit day running when the schedule leaves it out ([#533](https://github.com/KLTsai/next-is-you/issues/533)) ([bfa8efb](https://github.com/KLTsai/next-is-you/commit/bfa8efb165f23ca6f7b24191c2f32837bfeb2ff6))

## [0.10.0](https://github.com/KLTsai/next-is-you/compare/v0.9.0...v0.10.0) (2026-12-25)


### Features

* alert the captain when sending is interrupted ([#492](https://github.com/KLTsai/next-is-you/issues/492)) ([35e22bb](https://github.com/KLTsai/next-is-you/commit/35e22bbdc8b5331ddbaacf11365564ceacef98af))
* end a visit when its clinic ends, not at midnight ([#517](https://github.com/KLTsai/next-is-you/issues/517)) ([1edc568](https://github.com/KLTsai/next-is-you/commit/1edc568eb987b54f999b283aea85f081527d2cce))
* end the visit when the patient number leaves the list ([#494](https://github.com/KLTsai/next-is-you/issues/494)) ([f331df2](https://github.com/KLTsai/next-is-you/commit/f331df2609e707398785c72b9700cfca0c32d637)), closes [#169](https://github.com/KLTsai/next-is-you/issues/169)
* give up on a LINE message after five tries and say when the monthly limit is used up ([#510](https://github.com/KLTsai/next-is-you/issues/510)) ([461d0a5](https://github.com/KLTsai/next-is-you/commit/461d0a5d348d97ecc09c5d5ba68602db35f3b68f)), closes [#137](https://github.com/KLTsai/next-is-you/issues/137)
* keep an organizer's own LINE record working and let the captain put one back ([#518](https://github.com/KLTsai/next-is-you/issues/518)) ([6009346](https://github.com/KLTsai/next-is-you/commit/600934646d9b50ad0a890526f354a805127e4c45))
* let the captain run the pre-live detail page read from the organizer page ([#486](https://github.com/KLTsai/next-is-you/issues/486)) ([1055686](https://github.com/KLTsai/next-is-you/commit/1055686dd33684e502c1fa3733709a2a99d41f67))
* let the pre-live read cover the MED clinic schedule page ([#502](https://github.com/KLTsai/next-is-you/issues/502)) ([cf57f62](https://github.com/KLTsai/next-is-you/commit/cf57f623ea6a5fe0cf25aab71b1a990623620b6c))
* refuse duplicate visits and edits based on an out-of-date visit ([#493](https://github.com/KLTsai/next-is-you/issues/493)) ([38e7281](https://github.com/KLTsai/next-is-you/commit/38e728130dc972cc008a42518fef9af0b32507b6))
* return a running visit to draft when its clinic cannot happen ([#511](https://github.com/KLTsai/next-is-you/issues/511)) ([db588ed](https://github.com/KLTsai/next-is-you/commit/db588ed3518137f9a8af08d1d1b478a7191e1613))
* say across the organizer page that LINE notices are paused, and allow Start and Stop meanwhile ([#513](https://github.com/KLTsai/next-is-you/issues/513)) ([273d0e4](https://github.com/KLTsai/next-is-you/commit/273d0e435534e753e8d59b98e6982a34034931eb))
* send a family message only while the latest read still supports it ([#512](https://github.com/KLTsai/next-is-you/issues/512)) ([1c71966](https://github.com/KLTsai/next-is-you/commit/1c7196685621fa1dc6ce7fc9096af16fe5a5d30f))
* show when the clinic schedule was read, and keep it when a new read fails ([#497](https://github.com/KLTsai/next-is-you/issues/497)) ([cf6a058](https://github.com/KLTsai/next-is-you/commit/cf6a058a97eaeed635a3151bb0dc926e3d14976b))
* tell a first visit, a sign-out and a lapsed sign-in apart on the login screen ([#500](https://github.com/KLTsai/next-is-you/issues/500)) ([661d735](https://github.com/KLTsai/next-is-you/commit/661d735c89def2631d871827a9ae5f7510e01085))
* tell the family when the number may have been called between two reads ([#496](https://github.com/KLTsai/next-is-you/issues/496)) ([db04f56](https://github.com/KLTsai/next-is-you/commit/db04f567639bb6efa977a071fc8d5cf37fd95fb0))


### Bug Fixes

* accept NTUH clinics whose clinic type is blank ([#499](https://github.com/KLTsai/next-is-you/issues/499)) ([679b008](https://github.com/KLTsai/next-is-you/commit/679b008420be1395c88ebfa68fb7dab23a0a838e))
* keep the outcome of an organizer action in view ([#479](https://github.com/KLTsai/next-is-you/issues/479)) ([4dc9727](https://github.com/KLTsai/next-is-you/commit/4dc972765b05b62730ad9aaecab93833a70a6d48))
* name the check-in order as the clinic's in family reminders ([#498](https://github.com/KLTsai/next-is-you/issues/498)) ([232118c](https://github.com/KLTsai/next-is-you/commit/232118c58fc7f9ff9f880029fd8998042d5e7a98))
* name the department and session in Chinese on the organizer's visit cards ([#473](https://github.com/KLTsai/next-is-you/issues/473)) ([77d3ed1](https://github.com/KLTsai/next-is-you/commit/77d3ed17e815c5fd737c083aea99dd8edce41a47))
* record a refused visit-day picker read and finish a running scan ([#475](https://github.com/KLTsai/next-is-you/issues/475)) ([97ac524](https://github.com/KLTsai/next-is-you/commit/97ac524154b6b9ccc2bcd8d4ce88be282a4cf529))
* report the last completed scheduler tick, not the last started one ([#476](https://github.com/KLTsai/next-is-you/issues/476)) ([f7bd366](https://github.com/KLTsai/next-is-you/commit/f7bd3667534cf770b852a7c84ddb44168a266b79))
* tell an invitee with a lapsed sign-in to ask for a new invitation ([#482](https://github.com/KLTsai/next-is-you/issues/482)) ([b1ebf55](https://github.com/KLTsai/next-is-you/commit/b1ebf555a49ae67a4acfb97bba1de74748220d05))
* tidy the organizer card's clinic name, source status, form and focus styling ([#477](https://github.com/KLTsai/next-is-you/issues/477)) ([356f48a](https://github.com/KLTsai/next-is-you/commit/356f48afe03e543815c3905e97409016b970bd06)), closes [#437](https://github.com/KLTsai/next-is-you/issues/437)
* word the consent page's refusals by their error code ([#480](https://github.com/KLTsai/next-is-you/issues/480)) ([53309f5](https://github.com/KLTsai/next-is-you/commit/53309f57e3eadee8c59873635564231b3a60fadb))

## [0.9.0](https://github.com/KLTsai/next-is-you/compare/v0.8.0...v0.9.0) (2026-12-22)


### Features

* drive the clinic picker's schedule read in page-driven steps ([#371](https://github.com/KLTsai/next-is-you/issues/371)) ([#417](https://github.com/KLTsai/next-is-you/issues/417)) ([ac3ffec](https://github.com/KLTsai/next-is-you/commit/ac3ffecff733b1f14835522f0cd9984bc42d6dce))
* give every organizer action a specific error text and a browser journey ([#143](https://github.com/KLTsai/next-is-you/issues/143)) ([#440](https://github.com/KLTsai/next-is-you/issues/440)) ([13c206a](https://github.com/KLTsai/next-is-you/commit/13c206a9472d4f3f543e07312ed240358fbd9de7))
* make every organizer a recipient on LINE sign-in ([#419](https://github.com/KLTsai/next-is-you/issues/419)) ([efd62ef](https://github.com/KLTsai/next-is-you/commit/efd62ef0547a18a3d3ce28b0a0a98d2a04bf990c))
* record why and when each send interruption started and report the last tick time ([#443](https://github.com/KLTsai/next-is-you/issues/443)) ([e8e0174](https://github.com/KLTsai/next-is-you/commit/e8e0174c85fbe52a9c86ddaf04f88cd68e1fc605))
* refuse an unreadable clinic code at save and name the doctor's new room at Start ([#149](https://github.com/KLTsai/next-is-you/issues/149)) ([#463](https://github.com/KLTsai/next-is-you/issues/463)) ([8d66185](https://github.com/KLTsai/next-is-you/commit/8d66185795c733a9cf341d9908990441fb999f55))
* remind a number that is not checked in when the clinic nears or passes it ([#415](https://github.com/KLTsai/next-is-you/issues/415)) ([286229c](https://github.com/KLTsai/next-is-you/commit/286229c2311f0b814e62379b04fb6daf91007087))
* remind patients in check-in-order clinics ([#167](https://github.com/KLTsai/next-is-you/issues/167)) ([#451](https://github.com/KLTsai/next-is-you/issues/451)) ([75d1c0c](https://github.com/KLTsai/next-is-you/commit/75d1c0cc81872518dc27ed690608f5430dadd9ca))
* save a draft with its clinic to be chosen instead of typing a clinic code ([#466](https://github.com/KLTsai/next-is-you/issues/466)) ([ccea2a2](https://github.com/KLTsai/next-is-you/commit/ccea2a2ea9438ec725b60c010b61986af6455575))
* send the unavailable message from one trigger ([#468](https://github.com/KLTsai/next-is-you/issues/468)) ([8a73970](https://github.com/KLTsai/next-is-you/commit/8a73970ff5e52e87ea961380f4658069636cabd3))
* show not scheduled, cancelled and moved from the daily recheck on the draft card ([#413](https://github.com/KLTsai/next-is-you/issues/413)) ([e2fa899](https://github.com/KLTsai/next-is-you/commit/e2fa899f3136d85d858827702dc9f6d91e72a629))


### Bug Fixes

* answer a recipient removal correctly on a deployed Worker ([#461](https://github.com/KLTsai/next-is-you/issues/461)) ([8b14bb3](https://github.com/KLTsai/next-is-you/commit/8b14bb327fc85e1bd727529074315718a1d2b51a)), closes [#453](https://github.com/KLTsai/next-is-you/issues/453)
* do not report a highest called or check-in position left from an earlier session ([#470](https://github.com/KLTsai/next-is-you/issues/470)) ([f33a5f0](https://github.com/KLTsai/next-is-you/commit/f33a5f0455faeabf424ae7644ec5a56fb10aaaf8))
* do not send the check-in-order reminder to a patient already seen ([#467](https://github.com/KLTsai/next-is-you/issues/467)) ([b7c118c](https://github.com/KLTsai/next-is-you/commit/b7c118ca9ec377c5db9ff76ad2f3798a8cd160dd))
* stop saying an ended visit can be restarted in the last-recipient note ([#407](https://github.com/KLTsai/next-is-you/issues/407)) ([775bcd1](https://github.com/KLTsai/next-is-you/commit/775bcd128a0401db4aaeacade9341ab6ab7c0fbf))
* tell a LINE account that is not on the recipient list to contact the captain ([#444](https://github.com/KLTsai/next-is-you/issues/444)) ([ee31b27](https://github.com/KLTsai/next-is-you/commit/ee31b270b86fff5b2c1f32f18f2ea652262dd113))
* write the organizer sign-in recipient record under the send gate ([#439](https://github.com/KLTsai/next-is-you/issues/439)) ([89a58ad](https://github.com/KLTsai/next-is-you/commit/89a58ad463019a266acd55eac8e579e43f4a1d29))

## [0.8.0](https://github.com/KLTsai/next-is-you/compare/v0.7.0...v0.8.0) (2026-12-08)


### Features

* cancel a visit's pending reminders with its end reason when it ends ([#381](https://github.com/KLTsai/next-is-you/issues/381)) ([ee8680b](https://github.com/KLTsai/next-is-you/commit/ee8680ba3051363980121194c3b74104755fe578))
* end a visit in one ended state with its end reason and ended-at ([#375](https://github.com/KLTsai/next-is-you/issues/375)) ([b238841](https://github.com/KLTsai/next-is-you/commit/b238841a7e0440f40e3e66d62bb488676449f805))
* never reopen an ended visit for correction ([#373](https://github.com/KLTsai/next-is-you/issues/373)) ([008103b](https://github.com/KLTsai/next-is-you/commit/008103bebfc525e9f4438dbd45ffe0e49e2c74db))
* **reader:** scan the stored clinic schedule page in byte-bounded steps ([#383](https://github.com/KLTsai/next-is-you/issues/383)) ([d541e77](https://github.com/KLTsai/next-is-you/commit/d541e773ae1e1642848df89d89c98ab1abac5dcb))
* **reader:** Start waits on page-driven clinic schedule read steps ([#397](https://github.com/KLTsai/next-is-you/issues/397)) ([8ae512d](https://github.com/KLTsai/next-is-you/commit/8ae512d2087fbeb2991667f8b51dfe4324119517)), closes [#368](https://github.com/KLTsai/next-is-you/issues/368)
* **reader:** store clinic schedule page in reader Worker on Staging ([#377](https://github.com/KLTsai/next-is-you/issues/377)) ([3c65b1b](https://github.com/KLTsai/next-is-you/commit/3c65b1b23cc44dbf0ff77e7e3b714be4d37fd595))
* **reader:** the daily recheck steps its clinic schedule read by alarm ([#369](https://github.com/KLTsai/next-is-you/issues/369)) ([#384](https://github.com/KLTsai/next-is-you/issues/384)) ([6aa0220](https://github.com/KLTsai/next-is-you/commit/6aa0220bf52cf87c6a48f6d52d9f1970cc8440d1))
* show each ended visit's sentence from an end-reason catalog ([#382](https://github.com/KLTsai/next-is-you/issues/382)) ([509fff1](https://github.com/KLTsai/next-is-you/commit/509fff14207f977045ec43cc36b7da76f07fdbb4))


### Bug Fixes

* answer started when Start finds the visit already active ([#386](https://github.com/KLTsai/next-is-you/issues/386)) ([b70e454](https://github.com/KLTsai/next-is-you/commit/b70e454c205e86d2c265272238338b71f37224cd))
* **frontend:** head the visit list 叫號追蹤清單 instead of 進行中 ([#389](https://github.com/KLTsai/next-is-you/issues/389)) ([014fb93](https://github.com/KLTsai/next-is-you/commit/014fb93d85431a2b15e30f2ff9fcebbef28b636a))
* **reader:** retry a failed daily recheck on a bounded daytime schedule ([#385](https://github.com/KLTsai/next-is-you/issues/385)) ([dbcb220](https://github.com/KLTsai/next-is-you/commit/dbcb220d2b8a9778df4dcd19ae8450d949c15aaa))
* save and edit an evening draft without reading the clinic schedule ([#396](https://github.com/KLTsai/next-is-you/issues/396)) ([f278756](https://github.com/KLTsai/next-is-you/commit/f27875629820d04dab1dfd5a438727f45bd9f80a))

## [0.7.0](https://github.com/KLTsai/next-is-you/compare/v0.6.0...v0.7.0) (2026-12-04)


### Features

* read a whole clinic schedule page by streaming past its modal markup ([#351](https://github.com/KLTsai/next-is-you/issues/351)) ([869133d](https://github.com/KLTsai/next-is-you/commit/869133db25d07c5f667b1190af727e8dfe1eb1c2))
* remind checked-in patients by people ahead and drop the near reminder ([#335](https://github.com/KLTsai/next-is-you/issues/335)) ([c54cb52](https://github.com/KLTsai/next-is-you/commit/c54cb52057b7c01bc36b6f4974b5e73ce3c569d8))
* show 還沒開始叫號 on the card when the clinic has not started ([#330](https://github.com/KLTsai/next-is-you/issues/330)) ([#336](https://github.com/KLTsai/next-is-you/issues/336)) ([0c412b2](https://github.com/KLTsai/next-is-you/commit/0c412b208e5a71f969fcad5c25eb9ddb0eda8cd9))
* store the highest called and show it on the card ([#331](https://github.com/KLTsai/next-is-you/issues/331)) ([#338](https://github.com/KLTsai/next-is-you/issues/338)) ([9c6630c](https://github.com/KLTsai/next-is-you/commit/9c6630cd3aac8f4a7281a0b5157257cbeda87502))

## [0.6.0](https://github.com/KLTsai/next-is-you/compare/v0.5.1...v0.6.0) (2026-12-01)


### Features

* read NTUH detail page fields by what the page proves outside ophthalmology ([#333](https://github.com/KLTsai/next-is-you/issues/333)) ([49ea203](https://github.com/KLTsai/next-is-you/commit/49ea2033ef30f847d9a148ff5afbaa27cae4cab3))
* treat an evening session like any other and offer it where the schedule lists it ([#323](https://github.com/KLTsai/next-is-you/issues/323)) ([8edee09](https://github.com/KLTsai/next-is-you/commit/8edee09c78e95eadb877a4481ce0bcd4d78df60b))


### Bug Fixes

* keep a recipient's withdrawal from being undone by a concurrent opt-in ([#319](https://github.com/KLTsai/next-is-you/issues/319)) ([aa551fd](https://github.com/KLTsai/next-is-you/commit/aa551fd73c95ad51477679273489547b53516139)), closes [#239](https://github.com/KLTsai/next-is-you/issues/239)
* retry the digest read after the send gate's own write ([#311](https://github.com/KLTsai/next-is-you/issues/311)) ([a61650a](https://github.com/KLTsai/next-is-you/commit/a61650a88c093b394e04523bda3fb7719360543a))


### Performance

* back off polling of a stopping visit to stay within the Free plan ([#322](https://github.com/KLTsai/next-is-you/issues/322)) ([6bea9cc](https://github.com/KLTsai/next-is-you/commit/6bea9cc6c7a0080a620eddedd5513c465b159fd6))

## [0.5.1](https://github.com/KLTsai/next-is-you/compare/v0.5.0...v0.5.1) (2026-11-28)


### Bug Fixes

* **frontend:** fix note spacing, source link style and field names on the setup form ([#290](https://github.com/KLTsai/next-is-you/issues/290)) ([8b4dc11](https://github.com/KLTsai/next-is-you/commit/8b4dc11e51e5aa855daa46f296b2cf04a7a91bbe))
* **frontend:** name the department, date and session fields by their visible name only ([#295](https://github.com/KLTsai/next-is-you/issues/295)) ([b38fd94](https://github.com/KLTsai/next-is-you/commit/b38fd94dd69bfb269b5296c1215e3f6918f3c35b))
* **frontend:** remove the extra divider above the recipient names on a visit card ([54018f6](https://github.com/KLTsai/next-is-you/commit/54018f6be4fe134a67e1de15afcd629dd252d664))
* **frontend:** say a submitted past date is past only once on the setup form ([#296](https://github.com/KLTsai/next-is-you/issues/296)) ([a4ce30e](https://github.com/KLTsai/next-is-you/commit/a4ce30e9a4709b5ff17597e91ef73daa0c20260a))
* **frontend:** say 此診 in the clinic detail label and not-found refusal ([#275](https://github.com/KLTsai/next-is-you/issues/275)) ([72d6cc9](https://github.com/KLTsai/next-is-you/commit/72d6cc928f4d3136198baafa4ab8e586cc477227))
* **frontend:** use the agreed word 看診號碼 for the patient number on screen ([#292](https://github.com/KLTsai/next-is-you/issues/292)) ([f9583f8](https://github.com/KLTsai/next-is-you/commit/f9583f850520300989fe4ffa5640ce88ec8c713d))
* keep only the selected recipients after a draft edit ([#286](https://github.com/KLTsai/next-is-you/issues/286)) ([35d3dee](https://github.com/KLTsai/next-is-you/commit/35d3dee38529214ac3b8b3856d2db895518cf457))
* keep small-household reminder ticks within D1's Free plan query limit ([#281](https://github.com/KLTsai/next-is-you/issues/281)) ([d3a312b](https://github.com/KLTsai/next-is-you/commit/d3a312b54fe3e75fccf6571c95e36f840c057d4d))
* say why Start failed when the draft card is gone ([#269](https://github.com/KLTsai/next-is-you/issues/269)) ([ef0f268](https://github.com/KLTsai/next-is-you/commit/ef0f2680eaacdcc6e95d05cebe0c6d2274d2ffab))
* stop a failed gate step from pausing all sending ([#264](https://github.com/KLTsai/next-is-you/issues/264)) ([#270](https://github.com/KLTsai/next-is-you/issues/270)) ([f7768e7](https://github.com/KLTsai/next-is-you/commit/f7768e7319afd8ca0cbff9e3bf97b5ac1b4522ab))
* use the agreed words for call-number tracking on screen ([#268](https://github.com/KLTsai/next-is-you/issues/268)) ([44040e7](https://github.com/KLTsai/next-is-you/commit/44040e7fbd1c72bc23d44f2848cf4a064d736f7a))

## [0.5.0](https://github.com/KLTsai/next-is-you/compare/v0.4.0...v0.5.0) (2026-11-27)


### Features

* make an environment live from its committed config, with a rollback floor ([#245](https://github.com/KLTsai/next-is-you/issues/245)) ([e55bba9](https://github.com/KLTsai/next-is-you/commit/e55bba95efe699c215023a5b8011417ddc6f5874))

## [0.4.0](https://github.com/KLTsai/next-is-you/compare/v0.3.0...v0.4.0) (2026-11-24)


### Features

* allow only one running visit at a time ([#174](https://github.com/KLTsai/next-is-you/issues/174)) ([e97c757](https://github.com/KLTsai/next-is-you/commit/e97c757dd1ff88e9d9c41e515866ca6e34c36b0e))
* show paused reminders during send interruption ([#157](https://github.com/KLTsai/next-is-you/issues/157)) ([53553b9](https://github.com/KLTsai/next-is-you/commit/53553b987ecfe745868399b79c8db8d80a50ec39))


### Bug Fixes

* keep an invitee on the consent page until they join ([#161](https://github.com/KLTsai/next-is-you/issues/161)) ([a710d3e](https://github.com/KLTsai/next-is-you/commit/a710d3e2d07de9231acd245decfbf16459b37084))
* keep an open calendar and typed fields through background updates ([#190](https://github.com/KLTsai/next-is-you/issues/190)) ([#191](https://github.com/KLTsai/next-is-you/issues/191)) ([811375c](https://github.com/KLTsai/next-is-you/commit/811375c08e35bcfc5d3ce4a508346a637d35e489))
* keep the member label the organizer is typing ([#178](https://github.com/KLTsai/next-is-you/issues/178)) ([af084d2](https://github.com/KLTsai/next-is-you/commit/af084d212657b67d9904693635e2797646a70553))
* keep the page still and the typed field focused on repaint ([#185](https://github.com/KLTsai/next-is-you/issues/185)) ([#186](https://github.com/KLTsai/next-is-you/issues/186)) ([328d4d8](https://github.com/KLTsai/next-is-you/commit/328d4d87947285a449e624c92c748b0d1c4d9111))
* keep the page still when the date field has focus on repaint ([#182](https://github.com/KLTsai/next-is-you/issues/182)) ([#193](https://github.com/KLTsai/next-is-you/issues/193)) ([df18840](https://github.com/KLTsai/next-is-you/commit/df18840ef062da50f3474a6db4b9a1de5fcd952a))
* let the organizer pick the word while typing with an input method ([#195](https://github.com/KLTsai/next-is-you/issues/195)) ([#196](https://github.com/KLTsai/next-is-you/issues/196)) ([787d6a0](https://github.com/KLTsai/next-is-you/commit/787d6a0af5ba56888bdd3f14a1bd19c9d0c02493))
* match visit-day clinics before starting reminders ([#158](https://github.com/KLTsai/next-is-you/issues/158)) ([d233d40](https://github.com/KLTsai/next-is-you/commit/d233d400a9ac5f2b86eb9cd05c25938ba867e416))
* stop the registration number field from scrolling the page on repaint ([#185](https://github.com/KLTsai/next-is-you/issues/185)) ([#187](https://github.com/KLTsai/next-is-you/issues/187)) ([55de741](https://github.com/KLTsai/next-is-you/commit/55de741e4172e2b913053223cefa59a5a0eb5771))

## [0.3.0](https://github.com/KLTsai/next-is-you/compare/v0.2.3...v0.3.0) (2026-11-19)


### Features

* check saved drafts as soon as the hospital publishes their day ([4061cf5](https://github.com/KLTsai/next-is-you/commit/4061cf5b84b2f41ad1ab97649e19ccdd3892882a))
* explain a refused Start for a not-yet-published clinic schedule day ([63b19bc](https://github.com/KLTsai/next-is-you/commit/63b19bc5dd6e503c8c705a09f5efe14ee53f2ae2))
* make reminder setup independent of any one hospital ([42e709f](https://github.com/KLTsai/next-is-you/commit/42e709f0e9cf03424347b0a2b34595e07a572d8a))
* show a not-yet-published clinic schedule day in the setup form ([a41c269](https://github.com/KLTsai/next-is-you/commit/a41c269462e0d1f98836a216f3246035add7f931))
* show each clinic with the hospital's own label and published details ([7fcd836](https://github.com/KLTsai/next-is-you/commit/7fcd836fe7181fd89c72593975c98412a7009817))
* start a hospital that publishes only the current number on the visit day ([3f05848](https://github.com/KLTsai/next-is-you/commit/3f05848e8fb46db86fc1460d4717039307cd81e4))
* stop enumerating hospitals in the visits table ([7a1b103](https://github.com/KLTsai/next-is-you/commit/7a1b1037b6b5455c43792318cb3aabef77271453))
* word the current-number-only setup and refused Start for the organizer ([c62358a](https://github.com/KLTsai/next-is-you/commit/c62358ac0d633429a00121da0be5cd56c9232218))


### Bug Fixes

* announce the whole joined message to screen readers ([14e6dd6](https://github.com/KLTsai/next-is-you/commit/14e6dd675e31037a69d2d48c222cd33042d5c45e)), closes [#118](https://github.com/KLTsai/next-is-you/issues/118)
* do not memoise failed NTUH schedule reads and share the unpublished window rule ([81bf901](https://github.com/KLTsai/next-is-you/commit/81bf9019ade070ccc7b8af4bb44b07233c368baa))
* give a refused Start for an unpublished day a plain fallback text ([7ac7b79](https://github.com/KLTsai/next-is-you/commit/7ac7b79b20782350d8757e63c101b9a94606d681))
* keep a draft unchanged when Start is refused for an unpublished day ([c9ded31](https://github.com/KLTsai/next-is-you/commit/c9ded31aa9d5eabcee8cfb7e591937ae65ced3ea))
* keep cleaning up expired data while sends are held ([34b52e0](https://github.com/KLTsai/next-is-you/commit/34b52e0a9aa4ebda20ff673da38df1cd6c7bb346))
* keep cleaning up expired data while sends are held ([600d595](https://github.com/KLTsai/next-is-you/commit/600d5950074e94f915503b408eac8dc8cd8bffd4)), closes [#117](https://github.com/KLTsai/next-is-you/issues/117)
* let a reader answer not applicable and derive full schedule from both methods ([fd17e7d](https://github.com/KLTsai/next-is-you/commit/fd17e7d248b59e82cf85bfa9e63555d8e09d5953))
* match the sign-in failure page to the app and cover the joined state in the rehearsal ([813e089](https://github.com/KLTsai/next-is-you/commit/813e0890902c0f9a348a4ed1b24ef3457d4e76d4)), closes [#118](https://github.com/KLTsai/next-is-you/issues/118)
* refuse unsupported hospital drafts ([#132](https://github.com/KLTsai/next-is-you/issues/132)) ([6e27787](https://github.com/KLTsai/next-is-you/commit/6e27787ec6c906c4f12772862db2ed6f96052309))
* show a plain Chinese page when LINE sign-in or an invitation fails ([a3eeadf](https://github.com/KLTsai/next-is-you/commit/a3eeadf9ddd8074ebea476b9296c84944e7cb510))
* show a plain Chinese page when LINE sign-in or an invitation fails ([0d3590f](https://github.com/KLTsai/next-is-you/commit/0d3590fa5955a33e5c64413b617dc4f5f5589438)), closes [#118](https://github.com/KLTsai/next-is-you/issues/118)

## [0.2.3](https://github.com/KLTsai/next-is-you/compare/v0.2.2...v0.2.3) (2026-11-16)


### Bug Fixes

* rollback testing ([71ff166](https://github.com/KLTsai/next-is-you/commit/71ff166e5d10cb32a35ff979798ba0cc25daeed1))
* rollback testing ([e5f656c](https://github.com/KLTsai/next-is-you/commit/e5f656c5bf2ef619e024d8c3b205d4855f3aaf30))

## [0.2.2](https://github.com/KLTsai/next-is-you/compare/v0.2.1...v0.2.2) (2026-11-16)


### Bug Fixes

* remove blank line ([6ebc93d](https://github.com/KLTsai/next-is-you/commit/6ebc93d62ae24430054ae877315cbe74ab4065e4))
* remove blank line ([4585be2](https://github.com/KLTsai/next-is-you/commit/4585be243772b1e43801004c789cebd6702c6758))

## [0.2.1](https://github.com/KLTsai/next-is-you/compare/v0.2.0...v0.2.1) (2026-11-14)


### Documentation

* **ci-cd:** correct the bump rule for docs commits ([5c7c02f](https://github.com/KLTsai/next-is-you/commit/5c7c02f026c79a5e0a1d7d93f224e217f12bf644))
* **ci-cd:** record why a merged release PR must be promoted ([1a7e76e](https://github.com/KLTsai/next-is-you/commit/1a7e76e084790c211db39433706e6ae20b00475e))

## [0.2.0](https://github.com/KLTsai/next-is-you/compare/v0.1.0...v0.2.0) (2026-10-31)


### Features

* **ci-cd:** add release-please versioning and tagged production deploy ([5e433e4](https://github.com/KLTsai/next-is-you/commit/5e433e49189d18ea9333f813062bffc24835e7ff))
* **ci-cd:** add release-please versioning and tagged production deploy ([8652200](https://github.com/KLTsai/next-is-you/commit/865220056ab6deb9e714682e0106824f06c32239))
* **frontend:** catalog-driven cascading reminder-setup UI ([#47](https://github.com/KLTsai/next-is-you/issues/47)) ([#54](https://github.com/KLTsai/next-is-you/issues/54)) ([73260e2](https://github.com/KLTsai/next-is-you/commit/73260e2ba1aedc7a11820c0c2114b01cf6fc968e))
* **next_is_you:** serve a hospital catalog and clinic roster for the setup picker ([#47](https://github.com/KLTsai/next-is-you/issues/47)) ([#49](https://github.com/KLTsai/next-is-you/issues/49)) ([bec72a5](https://github.com/KLTsai/next-is-you/commit/bec72a5a6900983b782e70f5b947f686f8b25288))


### Bug Fixes

* **ci-cd:** baseline release-please at the current held production commit ([ba145d7](https://github.com/KLTsai/next-is-you/commit/ba145d72a5be91e6eed56e08bb587f2940299995))
* **ci-cd:** baseline release-please at the current held production commit ([f23ebf4](https://github.com/KLTsai/next-is-you/commit/f23ebf4b67d0c567c68aab61b098cf00766bca46))
* **ci-cd:** match production deploy to the prod GitHub Environment ([ab66637](https://github.com/KLTsai/next-is-you/commit/ab6663786bf3f081c33e72b2a2bd162ae6f0d801))
* **ci-cd:** match production deploy to the prod GitHub Environment ([f4bf056](https://github.com/KLTsai/next-is-you/commit/f4bf056b2ea749989f493b2d1ecfe32220d56807))
