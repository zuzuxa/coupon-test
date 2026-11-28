-- 优惠券—订单链路 建表脚本（MySQL 8.0）
CREATE DATABASE IF NOT EXISTS coupon DEFAULT CHARSET utf8mb4 COLLATE utf8mb4_general_ci;
USE coupon;

DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS coupon;
DROP TABLE IF EXISTS coupon_template;

CREATE TABLE coupon_template (
  id            BIGINT      NOT NULL AUTO_INCREMENT,
  name          VARCHAR(64) NOT NULL,
  face_value    INT         NOT NULL COMMENT '面额，单位：分',
  threshold     INT         NOT NULL COMMENT '门槛，单位：分',
  total_stock   INT         NOT NULL,
  per_user_limit INT        NOT NULL DEFAULT 1,
  valid_from    DATETIME    NOT NULL,
  valid_to      DATETIME    NOT NULL,
  status        TINYINT     NOT NULL DEFAULT 1 COMMENT '1 上架 0 下架',
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE coupon (
  id          BIGINT      NOT NULL AUTO_INCREMENT,
  user_id     VARCHAR(64) NOT NULL,
  template_id BIGINT      NOT NULL,
  status      VARCHAR(16) NOT NULL DEFAULT 'UNUSED'
              COMMENT 'UNUSED/LOCKED/USED/EXPIRED',
  order_id    BIGINT      NULL,
  received_at DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  used_at     DATETIME    NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_user_tpl (user_id, template_id),
  KEY idx_status (status),
  KEY idx_template (template_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE orders (
  id              BIGINT      NOT NULL AUTO_INCREMENT,
  user_id         VARCHAR(64) NOT NULL,
  coupon_id       BIGINT      NULL,
  amount          INT         NOT NULL COMMENT '原价，分',
  discount        INT         NOT NULL DEFAULT 0,
  pay_amount      INT         NOT NULL COMMENT '实付，分',
  status          VARCHAR(16) NOT NULL DEFAULT 'CREATED'
                  COMMENT 'CREATED/PAID/VERIFIED/REFUNDED/CANCELLED',
  idempotency_key VARCHAR(64) NULL,
  created_at      DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  paid_at         DATETIME    NULL,
  verified_at     DATETIME    NULL,
  refunded_at     DATETIME    NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_idem (idempotency_key),
  KEY idx_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
