# Version policy

Fusion Kernel is a new project; earlier Fusion V2/V3 names are historical development labels, not releases of this project.

Current development version: **0.1.0-dev** (no published release).
First testable release candidate series: 0.1.0-alpha.1, increment alpha sequence for subsequent test builds.
Use beta/rc only after corresponding validation; 1.0.0 requires a completed stable release and device acceptance.
Small changes increment patch, larger compatible feature changes increment minor, and incompatible major redesigns increment major after the stable release. Emergency hotfixes use a separate hotfix identifier on the affected version.
Linux upstream version, Android KMI, source SHA and build number are independent of project version. Never change the Linux version string to advertise a project release.
Fusion Control has its own independently versioned release cycle, also starting at 0.1.0-dev.
Preserve historical release tags in OnePlus13-kernel; they are not part of the new project version sequence. Do not tag or publish an unverified artifact.
