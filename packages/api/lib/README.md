# OTP CLI build instructions

This directory contains the Java entry point used by the API OTP subprocess flow.

## Files

- `OtpCli.java` — thin CLI wrapper that calls `com.hdcc.otp.services.biz.Client.certifyOTP(...)`
- `certifyOtp.jar` — vendor SDK jar provided inside the restricted environment
- `otp-cli.jar` — compiled CLI jar produced from `OtpCli.java`

## Prerequisites

- JDK 11+ available on `PATH`
- `certifyOtp.jar` copied into this directory

Verify the toolchain:

```bash
java -version
javac -version
jar --version
```

## Build `otp-cli.jar` with the vendor SDK on the classpath

From `packages/api/lib/`:

```bash
rm -rf build
mkdir -p build/cli
javac -cp certifyOtp.jar -d build/cli OtpCli.java
jar --create --file otp-cli.jar --main-class OtpCli -C build/cli .
```

This is the simple compile path. It produces `otp-cli.jar` containing only the `OtpCli` class.

## Run the CLI manually

Because the simple compile does not bundle SDK classes, runtime must include both jars on the classpath:

```bash
java -cp "otp-cli.jar:certifyOtp.jar" OtpCli tcapital user1 123456 your_asstsq 127.0.0.1
```

Expected result codes:

- `0` — OTP success
- `6000` — OTP failure
- anything else — system or configuration error

## Notes for API integration

`packages/api/src/analytics_agent_api/auth/login_router.py` currently invokes OTP with `java -jar <jar> ...`.
That launch form expects a self-contained runnable jar.
If you use the simple compile flow above, update the runtime invocation to use the classpath form instead:

```bash
java -cp "packages/api/lib/otp-cli.jar:packages/api/lib/certifyOtp.jar" OtpCli <companycode> <id> <otp> <asstsq> <userip>
```
