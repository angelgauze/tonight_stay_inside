# Vendored Java dependencies

These jars are only used for raw terminal input in interactive runs; game
logic never calls them. Scripted and parity runs do not need terminal input,
but the harness puts them on the classpath anyway so Java compiles uniformly.

| Jar | Version | Source | License |
|---|---|---|---|
| `jline-terminal-3.26.1.jar` | 3.26.1 | Maven Central, `org.jline:jline-terminal` | Apache-2.0 |
| `jline-terminal-jansi-3.26.1.jar` | 3.26.1 | Maven Central, `org.jline:jline-terminal-jansi` | Apache-2.0 |
| `jansi-2.4.1.jar` | 2.4.1 | Maven Central, `org.fusesource.jansi:jansi` | Apache-2.0 |

Downloaded from `https://repo1.maven.org/maven2/`. Keep the binary jars in the
repository so the Java build works offline.
