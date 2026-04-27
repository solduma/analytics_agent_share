package com.hdcc.otp.services.biz;

public class Client {
    public String certifyOTP(String companyCode, String id, String otp, String asstsq, String userIp) {
        return "123456".equals(otp) ? "0" : "6000";
    }
}
