# Jolly release policy

The first numbered line is **0.1.0** (alpha). The original unnumbered checkout
is treated as 0.x for upgrades. **1.0.0** is reserved for the plugin cutover.
Tags are maintainer actions. A version in a PR does not publish a release.

* Use MAJOR.MINOR.PATCH in VERSION and an annotated vMAJOR.MINOR.PATCH tag
  on the matching commit. Keep compatible features in minor releases and
  fixes in patch releases. Document migration steps for breaking changes.
* Application versions, storage migration numbers and the dashboard's live
  change token are independent. Use `board version` to identify the app.
* Before publishing v1, ship the update guard and migration tooling on 0.x.
  Get every host onto that bridge first. The original updater follows main
  without inspecting VERSION. Keep main on 0.x until older clients are retired.
* Test both a fresh install and an upgrade from a populated database. Check
  release tags and backup recovery in a disposable checkout. Never move a tag
  to a different release after publication.
