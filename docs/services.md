# {octicon}`server` Services of macOS

The roles turn off each service that their [policy](roles.md#policy) does not keep. Each family says what it does, and what turning it off costs.

Each service links to a page of its own, with its facts and its notes on how it behaves. The notes are the comment below the table of the service in `inframac/data/services/`: the edit link of the page opens that file.

Some services stay off until an override turns them on. On macOS 27.2.1, the property lists of 31 daemons and 1 agent set `Disabled`, like those of `com.apple.smbd`, `com.apple.AEServer` and `com.apple.tftpd`. launchd runs such a service only after `launchctl enable` writes an override for it, as for `com.openssh.sshd` once Remote Login is on. A record that turns one off pins that state.

The catalog holds what a scan of macOS found: the label inside each property list of its `LaunchDaemons` and `LaunchAgents` folders. `launchctl` takes that label, which can differ from the name of the file. On macOS 27.2.1, 59 of the 925 property lists of these folders hold another label, and a command that names such a file acts on no service. Setup scripts name these files of macOS 27.2.1 in place of their labels:

```{container} wrap-code
`com.apple.avconferenced.plist`
: [`com.apple.videoconference.camera`](services/com.apple.videoconference.camera.md)

`com.apple.cloudpaird.plist`
: [`com.apple.BTServer.cloudpairing`](services/com.apple.BTServer.cloudpairing.md)

`com.apple.CloudSettingsSyncAgent.plist`
: [`com.apple.cloudsettingssyncagent`](services/com.apple.cloudsettingssyncagent.md)

`com.apple.CommCenter-osx.plist`
: [`com.apple.CommCenter`](services/com.apple.CommCenter.md)

`com.apple.findmymac.plist`
: [`com.apple.findmymacd`](services/com.apple.findmymacd.md)

`com.apple.iCloudUserNotifications.plist`
: [`com.apple.iCloudUserNotificationsd`](services/com.apple.iCloudUserNotificationsd.md)

`com.apple.imtransferagent.plist`
: [`com.apple.imcore.imtransferagent`](services/com.apple.imcore.imtransferagent.md)

`com.apple.macos.studentd.plist`
: [`com.apple.studentd`](services/com.apple.studentd.md)

`com.apple.Maps.pushdaemon.plist`
: [`com.apple.Maps.mapspushd`](services/com.apple.Maps.mapspushd.md)

`com.apple.networkserviceproxy-osx.plist`
: [`com.apple.networkserviceproxy`](services/com.apple.networkserviceproxy.md)

`com.apple.notificationcenterui.plist`
: [`com.apple.notificationcenterui.agent`](services/com.apple.notificationcenterui.agent.md)

`com.apple.rapportd-user.plist`
: [`com.apple.rapportd`](services/com.apple.rapportd.md)

`com.apple.sidecar-hid-relay.plist`
: [`com.apple.sidecar-display-agent`](services/com.apple.sidecar-display-agent.md)

`com.apple.SSInvitationAgent.plist`
: [`com.apple.ssinvitationagent`](services/com.apple.ssinvitationagent.md)
```

Other labels have no property list: launchd runs each XPC service of a framework under its bundle ID, in the `user` domain of each account or in the `system` domain. On macOS 27.2.1, `launchctl print` gives the type `XPCService` for `com.apple.geod`, `com.apple.CloudPhotosConfiguration`, `com.apple.iCloudHelper` and `com.apple.siri.context.service` in the `user` domain, and for `com.apple.siri.acousticsignature` in the `system` domain. The catalog holds none of them.

Setup scripts also name labels that no scanned version, from 15.8.2 on, ships in a property list, and that launchd of macOS 27.2.1 knows neither in the `system` domain nor in the domains of an account. A record that names one of them would act on nothing:

```{container} wrap-code
`com.apple.AddressBook.ContactsAccountsService`, `com.apple.aiml.appleintelligenceserviced`, `com.apple.AirPlayReceiver`, `com.apple.ap.adservicesd`, `com.apple.CalendarAgent`, `com.apple.ContactsAgent`, `com.apple.coreduetd.knowledge-agent`, `com.apple.DiagnosticReportCleanup`, `com.apple.ftpd`, `com.apple.icloud.d`, `com.apple.icloud.fmfd`, `com.apple.icloud.helper`, `com.apple.icloud.presence`, `com.apple.icloud.search`, `com.apple.intelligenced`, `com.apple.iTunesHelper.launcher`, `com.apple.java.InstallOnDemand`, `com.apple.LiveLookup.agent`, `com.apple.mlruntime`, `com.apple.personalcontextd`, `com.apple.PrivacyIntelligence`, `com.apple.ReportCrash.Self`, `com.apple.ReportPanic`, `com.apple.SafariCloudHistoryPushAgent`, `com.apple.safaridavclient`, `com.apple.SafariPlugInUpdateNotifier`, `com.apple.sharekit.agent`, `com.apple.shortcuts.useractivity`, `com.apple.siri-distributed-evaluation`, `com.apple.siri.morphunassetsupdaterd`, `com.apple.softwareupdate_notify_agent`, `com.apple.spatialBrain`, `com.apple.telnetd`, `com.apple.TMHelperAgent.SetupOffer`, `com.apple.WeatherKit.service` and `com.apple.WiFiVelocityAgent`.
```

```{todo}
Sort into their families the services that only older versions of macOS ship, which the merge of the scans put in `other.toml`.
```

```{python:render}
from inframac.pages import role_legend

print(role_legend())
```

```{python:render}
from inframac.catalog import load_catalog
from inframac.engine.run import bundled_records
from inframac.pages import render_page

print(render_page(load_catalog(), bundled_records()))
```
