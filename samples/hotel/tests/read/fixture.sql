CREATE DATABASE hotel_read;
USE hotel_read;
CREATE TABLE Application (Id INT PRIMARY KEY);
CREATE TABLE Hotels (Id INT PRIMARY KEY, AppId INT NOT NULL);
CREATE TABLE HotelFacilities (Id INT PRIMARY KEY, Name VARCHAR(64) NOT NULL);
CREATE TABLE Hotels_Facilities (Id INT PRIMARY KEY, Hotels INT NOT NULL, Facilities INT NOT NULL, Popular INT NOT NULL);
INSERT INTO Application VALUES (1);
INSERT INTO Hotels VALUES (10,1),(20,1),(30,1),(40,1),(50,1);
INSERT INTO HotelFacilities VALUES (1,'Pool'),(2,'Spa'),(3,'Gym');
INSERT INTO Hotels_Facilities VALUES
    (101,10,1,1),(201,20,1,1),(202,20,2,1),(203,20,3,0),
    (301,30,1,1),(401,40,2,0),(501,50,3,1);
