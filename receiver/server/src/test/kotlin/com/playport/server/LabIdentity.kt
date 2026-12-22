package com.playport.server

import org.bouncycastle.asn1.x500.X500Name
import org.bouncycastle.cert.jcajce.JcaX509v3CertificateBuilder
import org.bouncycastle.operator.jcajce.JcaContentSignerBuilder
import java.math.BigInteger
import java.nio.file.Files
import java.nio.file.Path
import java.security.KeyPairGenerator
import java.security.spec.ECGenParameterSpec
import java.util.Date

/** A throwaway accessory key and self-signed certificate, made anew for each run: nothing an iPhone would accept. */
internal object LabIdentity {
    fun write(directory: Path) {
        val pair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        val name = X500Name("CN=AutoPlay synthetic test only")
        val certificate = JcaX509v3CertificateBuilder(name, BigInteger.ONE, Date(0), Date(4102444800000L), name, pair.public)
            .build(JcaContentSignerBuilder("SHA256withECDSA").build(pair.private))
        Files.createDirectories(directory)
        Files.write(directory.resolve("identity.pk8"), pair.private.encoded)
        Files.write(directory.resolve("certificate.p7b"), certificate.encoded)
    }
}
