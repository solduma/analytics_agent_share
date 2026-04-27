public class OtpCli {
    public static void main(String[] args) throws Exception {
        String companyCode = args[0];
        String id = args[1];
        String otp = args[2];
        String asstsq = args[3];
        String userIp = args[4];

        com.hdcc.otp.services.biz.Client client = new com.hdcc.otp.services.biz.Client();
        System.out.println(client.certifyOTP(companyCode, id, otp, asstsq, userIp));
    }
}
